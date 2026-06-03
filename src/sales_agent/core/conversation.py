"""Multi-turn conversation runner: greeting + alternating loop + termination.

Owns the full call lifecycle. Catches every failure mode that should produce
artifacts rather than crash the CLI: ``EnvelopeGenerationError`` from U5 and
unhandled ``prospect_callback`` exceptions both terminate the call with
``agent_error`` and a captured error summary.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable, Literal

from sales_agent.contracts.envelope import Envelope
from sales_agent.contracts.events import Event
from sales_agent.contracts.state import AgentState, StateUpdates, merge_state
from sales_agent.core.turn import (
    EnvelopeGenerationError,
    EnvelopeModel,
    Turn,
    run_turn,
)

logger = logging.getLogger(__name__)


DEFAULT_MAX_TURNS = 40


TerminationReason = Literal[
    "booked",
    "escalated",
    "prospect_ended",
    "max_turns",
    "agent_error",
]


ProspectCallback = Callable[[list[Turn]], str | None]
"""Returns the next prospect utterance, or None to signal the prospect ended the call.

Receives the running transcript so the callback can play a persona that responds
in context (used by the synthetic-prospect harness). For deterministic test
fixtures (and the CLI's --prospect-script mode), the callback can ignore the
transcript and walk a pre-canned script.
"""


OnAgentTurn = Callable[[Envelope, bool], None]
"""Side-effect hook fired right after each agent envelope is recorded.

Receives ``(envelope, is_terminal)`` where ``is_terminal`` is True when this
envelope's events end the call (``book_trial``/``escalate``). Crucially it fires
for the TERMINAL turn too — the runner returns immediately on a terminal event
and never calls ``prospect_callback`` again, so this is the *only* hook the voice
adapter (U5) gets to speak the closing "I've booked your trial" line.

Default is ``None`` (no-op): the harness and text CLI pass nothing, so their
behavior and artifacts are unchanged. An exception raised here is caught and
ends the call as ``agent_error`` (a TTS failure should produce artifacts, not
crash), mirroring ``prospect_callback`` exception handling.
"""


@dataclass
class CallResult:
    """Output of one full call lifecycle."""

    final_state: AgentState
    transcript: list[Turn] = field(default_factory=list)
    audit_log: list[Event] = field(default_factory=list)
    termination_reason: TerminationReason = "max_turns"
    error: str | None = None


class ConversationRunner:
    """Runs one call end-to-end.

    Lifecycle:
      1. Greeting (turn 0, agent, ``prospect_turn=None``).
      2. Alternating prospect / agent turns until termination.

    After every agent envelope is recorded — including the terminal one — the
    optional ``on_agent_turn(envelope, is_terminal)`` hook fires. This is the seam
    the voice adapter (U5) uses to speak each turn; it is a no-op when unset, so the
    harness/CLI are unaffected.

    Termination check order (highest-priority first inside an envelope):
      1. ``EnvelopeGenerationError`` from U5 → ``agent_error``.
      2. ``prospect_callback`` raised → ``agent_error``.
      3. ``book_trial`` event in envelope → ``booked``.
      4. ``escalate`` event in envelope → ``escalated``.
      5. ``prospect_callback`` returned ``None`` → ``prospect_ended``.
      6. ``next_turn_index >= max_turns`` → ``max_turns``.

    State starts empty on every ``run()`` call UNLESS ``initial_state`` is supplied
    (cross-call memory: a returning lead is seeded from
    ``sales_agent.memory.seed_state_from_record``). ``prior_transcript`` carries the
    earlier call's turns into the prompt as context without joining this call's
    transcript. Both default to empty, so the harness/CLI/voice paths that pass
    nothing behave exactly as before (the origin-R12 single-call semantics).
    """

    def __init__(
        self,
        prospect_callback: ProspectCallback,
        system_prompt: str,
        model: EnvelopeModel,
        max_turns: int = DEFAULT_MAX_TURNS,
        on_agent_turn: OnAgentTurn | None = None,
        initial_state: AgentState | None = None,
        prior_transcript: list[Turn] | None = None,
    ) -> None:
        if max_turns < 1:
            raise ValueError(f"max_turns must be >= 1, got {max_turns}")
        self.prospect_callback = prospect_callback
        self.system_prompt = system_prompt
        self.model = model
        self.max_turns = max_turns
        self.on_agent_turn = on_agent_turn
        self.initial_state = initial_state
        self.prior_transcript = prior_transcript

    def run(self) -> CallResult:
        state = self.initial_state.model_copy(deep=True) if self.initial_state else AgentState()
        transcript: list[Turn] = []
        audit_log: list[Event] = []
        next_turn_index = 0

        # ---- Greeting turn ----
        greeting = self._safe_run_turn(None, state, transcript)
        if isinstance(greeting, str):
            return CallResult(
                final_state=state,
                transcript=transcript,
                audit_log=audit_log,
                termination_reason="agent_error",
                error=greeting,
            )
        envelope = greeting
        transcript.append(Turn(role="agent", text=envelope.text, turn_index=next_turn_index))
        audit_log.extend(envelope.events)
        state = merge_state(state, envelope.state_updates)
        state = _reconcile_state_with_terminal_events(state, envelope.events)
        next_turn_index += 1

        terminal = _terminal_reason_from_events(envelope.events)
        hook_error = self._emit_agent_turn(envelope, terminal is not None)
        if hook_error is not None:
            return CallResult(state, transcript, audit_log, "agent_error", error=hook_error)
        if terminal is not None:
            return CallResult(state, transcript, audit_log, terminal)

        # ---- Alternating loop ----
        while next_turn_index < self.max_turns:
            # Prospect turn
            try:
                prospect_text = self.prospect_callback(transcript)
            except Exception as exc:
                logger.exception("prospect_callback raised")
                return CallResult(
                    final_state=state,
                    transcript=transcript,
                    audit_log=audit_log,
                    termination_reason="agent_error",
                    error=f"prospect_callback raised: {type(exc).__name__}: {exc}",
                )

            if prospect_text is None:
                return CallResult(
                    final_state=state,
                    transcript=transcript,
                    audit_log=audit_log,
                    termination_reason="prospect_ended",
                )

            transcript.append(
                Turn(role="prospect", text=prospect_text, turn_index=next_turn_index)
            )
            next_turn_index += 1

            if next_turn_index >= self.max_turns:
                return CallResult(
                    final_state=state,
                    transcript=transcript,
                    audit_log=audit_log,
                    termination_reason="max_turns",
                )

            # Agent turn
            agent_result = self._safe_run_turn(prospect_text, state, transcript)
            if isinstance(agent_result, str):
                return CallResult(
                    final_state=state,
                    transcript=transcript,
                    audit_log=audit_log,
                    termination_reason="agent_error",
                    error=agent_result,
                )
            envelope = agent_result
            transcript.append(
                Turn(role="agent", text=envelope.text, turn_index=next_turn_index)
            )
            audit_log.extend(envelope.events)
            state = merge_state(state, envelope.state_updates)
            state = _reconcile_state_with_terminal_events(state, envelope.events)
            next_turn_index += 1

            terminal = _terminal_reason_from_events(envelope.events)
            hook_error = self._emit_agent_turn(envelope, terminal is not None)
            if hook_error is not None:
                return CallResult(
                    final_state=state,
                    transcript=transcript,
                    audit_log=audit_log,
                    termination_reason="agent_error",
                    error=hook_error,
                )
            if terminal is not None:
                return CallResult(state, transcript, audit_log, terminal)

        return CallResult(
            final_state=state,
            transcript=transcript,
            audit_log=audit_log,
            termination_reason="max_turns",
        )

    def _safe_run_turn(
        self,
        prospect_turn: str | None,
        state: AgentState,
        transcript: list[Turn],
    ) -> Envelope | str:
        """Run one agent turn. Return the Envelope on success, or an error string on failure."""
        turn_index = len(transcript)
        try:
            return run_turn(
                prospect_turn,
                state,
                transcript,
                self.model,
                system_prompt=self.system_prompt,
                prior_transcript=self.prior_transcript,
            )
        except EnvelopeGenerationError as exc:
            logger.warning("EnvelopeGenerationError at turn_index=%d", turn_index)
            return f"EnvelopeGenerationError at turn {turn_index}: {exc}"

    def _emit_agent_turn(self, envelope: Envelope, is_terminal: bool) -> str | None:
        """Fire the ``on_agent_turn`` hook. Return an error string if it raised.

        Side effects only (e.g. voice TTS). A raised exception is caught and turned
        into an ``agent_error`` termination by the caller — a failed playback should
        write artifacts, not crash the call (same posture as ``prospect_callback``).
        """
        if self.on_agent_turn is None:
            return None
        try:
            self.on_agent_turn(envelope, is_terminal)
            return None
        except Exception as exc:
            logger.exception("on_agent_turn raised")
            return f"on_agent_turn raised: {type(exc).__name__}: {exc}"


def _reconcile_state_with_terminal_events(
    state: AgentState, events: list[Event]
) -> AgentState:
    """Ensure state.booked / state.escalated mirror terminal events in the same turn.

    The agent is supposed to emit the corresponding ``state_updates`` (booked=True
    on book_trial, escalated=True on escalate) but may forget. This defensive
    reconcile keeps ``final_state`` and ``termination_reason`` from diverging in
    ``result.json``, which downstream harness scoring depends on.
    """
    has_book = any(e.type == "book_trial" for e in events)
    has_escalate = any(e.type == "escalate" for e in events)
    if has_book and not state.booked:
        state = merge_state(state, StateUpdates(booked=True))
    if has_escalate and not state.escalated:
        state = merge_state(state, StateUpdates(escalated=True))
    return state


def _terminal_reason_from_events(events: list[Event]) -> TerminationReason | None:
    """Return the terminal-event reason for this envelope, or None if non-terminal.

    Priority: book_trial wins over escalate when (defensively) both are emitted in
    the same envelope. This is documented as the priority order in the runner's
    class docstring and should not be reachable under a well-prompted agent.
    """
    has_book = any(e.type == "book_trial" for e in events)
    has_escalate = any(e.type == "escalate" for e in events)
    if has_book and has_escalate:
        logger.warning(
            "envelope contained both book_trial and escalate events; "
            "treating as booked per documented priority"
        )
        return "booked"
    if has_book:
        return "booked"
    if has_escalate:
        return "escalated"
    return None
