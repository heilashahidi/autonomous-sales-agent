"""Voice driver: bridge the audio channel to the unchanged ConversationRunner.

The driver owns no conversation logic — it wires two seams the runner already
exposes:

    listen() ──STT──▶ prospect_callback ──▶ ConversationRunner.run()
                                              │ envelope per turn
    play() ◀──TTS(Hallie)◀── on_agent_turn ◀─┘  (fires incl. terminal turn)

Decisions realized here (U5 plan):
  - Barge-in: NON-terminal turns play interruptibly (the prospect can cut in);
    TERMINAL turns (book_trial/escalate) play to completion so the booking
    confirmation is always fully heard.
  - spoken_text: what actually played is recorded per agent turn in fire order
    (``playbacks``) — NOT mutated onto the frozen Turn — so artifacts can show
    "heard" vs "intended" and the byte-identical CLI/harness path stays clean.
  - Silence vs thinking: a silence timeout triggers ONE re-prompt; a second
    silence ends the call as prospect_ended. A short pause just keeps listening.
  - STT failure raises out of prospect_callback → the runner records agent_error
    (a transcription failure writes artifacts, not a crash).

``run()`` is synchronous: it is the unit of work the server (U5e) hands to an
executor, with the chat-model timeout configured where the model is built. Audio
transport + VAD live behind ``AudioChannel`` so this is fully testable offline.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable, Iterable, Protocol, runtime_checkable

from sales_agent.contracts.envelope import Envelope
from sales_agent.contracts.state import AgentState
from sales_agent.core.conversation import (
    CallResult,
    ConversationRunner,
    DEFAULT_MAX_TURNS,
)
from sales_agent.core.turn import EnvelopeModel, Turn
from voice.speaker import Speaker
from voice.transcriber import Transcriber

logger = logging.getLogger(__name__)

DEFAULT_REPROMPT = "Sorry, are you still there?"
DEFAULT_AUDIO_FILENAME = "utterance.webm"


class SilenceTimeout(Exception):
    """Raised by ``AudioChannel.listen`` when the prospect is silent past the threshold.

    The driver distinguishes a thinking pause (the channel keeps waiting) from an
    abandoned call: it re-prompts once, then treats a second timeout as a hangup.
    """


@dataclass
class PlaybackResult:
    """Outcome of playing one utterance to the prospect."""

    completed: bool
    chunks_sent: int


@dataclass
class TurnPlayback:
    """What actually played for one agent turn (recorded in fire order)."""

    text: str
    interrupted: bool
    chunks_sent: int


@runtime_checkable
class AudioChannel(Protocol):
    """The audio transport the driver talks to (a WebSocket session in U5e)."""

    def listen(self) -> bytes | str | None:
        """Block until the prospect finishes an utterance.

        Return ``bytes`` for a spoken utterance (the driver runs STT), ``str`` for
        a typed utterance (used directly — the text-fallback path), or ``None`` on
        hangup / channel close. Raise :class:`SilenceTimeout` when no speech arrives
        within the silence threshold.
        """
        ...

    def play(self, chunks: Iterable[bytes], *, interruptible: bool) -> PlaybackResult:
        """Play audio chunks to the prospect.

        When ``interruptible`` and the prospect barges in, stop early and return
        ``completed=False``. When not interruptible, play to completion.
        """
        ...


@dataclass
class VoiceDriver:
    """Run one voice call by driving the runner through the audio channel."""

    channel: AudioChannel
    transcriber: Transcriber
    speaker: Speaker
    model: EnvelopeModel
    system_prompt: str
    max_turns: int = DEFAULT_MAX_TURNS
    reprompt_text: str = DEFAULT_REPROMPT
    audio_filename: str = DEFAULT_AUDIO_FILENAME
    # Optional (role, text) sink so the UI can render a live transcript. Roles:
    # "you" (prospect, post-STT) and "hallie" (agent, the envelope text). Best-effort:
    # a failed send is logged, never ends the call.
    on_transcript: Callable[[str, str], None] | None = None
    # Cross-call memory seed (set by the server from a returning lead's record).
    # Both default to None → first-time-lead behavior, unchanged.
    initial_state: AgentState | None = None
    prior_transcript: list[Turn] | None = None

    playbacks: list[TurnPlayback] = field(default_factory=list, init=False)

    def run(self) -> CallResult:
        """Run the full call. ``self.playbacks`` holds per-agent-turn spoken records."""
        runner = ConversationRunner(
            prospect_callback=self._prospect_callback,
            system_prompt=self.system_prompt,
            model=self.model,
            max_turns=self.max_turns,
            on_agent_turn=self._on_agent_turn,
            initial_state=self.initial_state,
            prior_transcript=self.prior_transcript,
        )
        return runner.run()

    # --- seams the runner calls -------------------------------------------------

    def _prospect_callback(self, transcript: list[Turn]) -> str | None:
        """Capture the next prospect utterance as text, or None to end the call.

        A silence timeout re-prompts once, then ends the call. A transcription
        error propagates (the runner turns it into agent_error).
        """
        reprompted = False
        while True:
            try:
                item = self.channel.listen()
            except SilenceTimeout:
                if reprompted:
                    logger.info("second silence after re-prompt; ending call")
                    return None
                reprompted = True
                logger.info("silence timeout; re-prompting once")
                self._speak(self.reprompt_text, interruptible=True)
                continue
            if item is None:
                return None  # hangup / channel closed
            # str = typed utterance (text fallback, no STT); bytes = spoken audio.
            text = (
                item
                if isinstance(item, str)
                else self.transcriber.transcribe(item, filename=self.audio_filename)
            )
            self._emit_transcript("you", text)
            return text

    def _on_agent_turn(self, envelope: Envelope, is_terminal: bool) -> None:
        """Speak the agent's turn. Terminal turns are protected from barge-in."""
        self._emit_transcript("hallie", envelope.text)
        result = self._speak(envelope.text, interruptible=not is_terminal)
        self.playbacks.append(
            TurnPlayback(
                text=envelope.text,
                interrupted=not result.completed,
                chunks_sent=result.chunks_sent,
            )
        )

    # --- helper -----------------------------------------------------------------

    def _speak(self, text: str, *, interruptible: bool) -> PlaybackResult:
        return self.channel.play(self.speaker.stream(text), interruptible=interruptible)

    def _emit_transcript(self, role: str, text: str) -> None:
        if self.on_transcript is None:
            return
        try:
            self.on_transcript(role, text)
        except Exception:  # noqa: BLE001 - transcript is best-effort, never fatal
            logger.debug("on_transcript failed", exc_info=True)
