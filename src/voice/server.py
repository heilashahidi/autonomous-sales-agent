"""FastAPI WebSocket server: the live AudioChannel for the voice demo (U5e).

The driver is synchronous and runs in an executor thread; the WebSocket is async.
``WebSocketAudioChannel`` bridges the two with a thread-safe inbound queue (audio
utterances + hangup) and an interrupt Event (barge-in), and sends outbound audio
+ control via injected callables. Those callables are the ONLY asyncio touch
point, so the channel itself unit-tests with plain queues/threads — no event loop,
no FastAPI.

Wire protocol (browser ⇄ server)::

    client → server                          server → client
      binary  = mic audio chunks               binary = TTS audio chunks (Hallie)
      {"type":"end_of_utterance"}              {"type":"speaking_start"}
      {"type":"interrupt"}   (barge-in)        {"type":"speaking_end","interrupted":bool}
      {"type":"hangup"}                        {"type":"listening"}
                                               {"type":"done","termination_reason":...,"run_dir":...}

The async reader accumulates binary frames into one utterance and pushes it to the
inbound queue on ``end_of_utterance``; ``interrupt`` sets the Event; ``hangup`` /
disconnect pushes the close sentinel. On completion the server writes the
CLI-shape artifacts (with ``spoken_text`` merged onto agent rows) via
``sales_agent.artifacts`` and sends ``done``.

Concurrency note (accepted scope, U5 plan / outside-voice #4): single-session
demo. A driver thread blocked in ``model.invoke`` can't be cancelled on hangup; a
chat-model timeout (set where the model is built) bounds it. Multi-session
hardening is a TODO.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import threading
from pathlib import Path
from typing import Any, Callable, Iterable

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from sales_agent.artifacts import build_result_payload, make_run_dir, write_artifacts
from sales_agent.contracts.envelope import Envelope
from sales_agent.core.conversation import CallResult
from sales_agent.core.turn import EnvelopeModel, Turn
from sales_agent.memory import (
    FileMemoryStore,
    prior_turns_as_turns,
    record_after_call,
    seed_state_from_record,
)
from sales_agent.prompts.loader import assemble_system_prompt
from sales_agent.providers.chat import build_structured_model
from sales_agent.versioning import compute_agent_version
from voice.driver import PlaybackResult, TurnPlayback, VoiceDriver
from voice.speaker import ElevenLabsSpeaker, Speaker
from voice.transcriber import OpenAITranscriber, Transcriber

logger = logging.getLogger(__name__)

DEFAULT_SILENCE_TIMEOUT = 8.0
DEFAULT_OUTPUT_DIR = Path("runs")

# Inbound sentinel: the prospect hung up / the channel closed.
CLOSE = object()


class WebSocketAudioChannel:
    """Sync ``AudioChannel`` backed by a thread-safe queue + interrupt Event.

    asyncio is reached only through ``send_audio`` / ``send_control`` (injected),
    so this is unit-testable with no event loop.
    """

    def __init__(
        self,
        *,
        inbound: "queue.Queue[Any]",
        interrupt: threading.Event,
        send_audio: Callable[[bytes], None],
        send_control: Callable[[dict[str, Any]], None],
        silence_timeout: float = DEFAULT_SILENCE_TIMEOUT,
    ) -> None:
        self._inbound = inbound
        self._interrupt = interrupt
        self._send_audio = send_audio
        self._send_control = send_control
        self._silence_timeout = silence_timeout

    def listen(self) -> bytes | str | None:
        self._send_control({"type": "listening"})
        try:
            item = self._inbound.get(timeout=self._silence_timeout)
        except queue.Empty:
            from voice.driver import SilenceTimeout

            raise SilenceTimeout()
        if item is CLOSE:
            return None
        return item  # bytes (spoken → STT) or str (typed → used directly)

    def play(self, chunks: Iterable[bytes], *, interruptible: bool) -> PlaybackResult:
        self._interrupt.clear()  # fresh per turn — ignore stale barge-ins
        self._send_control({"type": "speaking_start"})
        sent = 0
        iterator = iter(chunks)
        completed = True
        for chunk in iterator:
            if interruptible and self._interrupt.is_set():
                close = getattr(iterator, "close", None)
                if close is not None:
                    close()  # abort synthesis
                completed = False
                break
            self._send_audio(chunk)
            sent += 1
        self._send_control({"type": "speaking_end", "interrupted": not completed})
        return PlaybackResult(completed=completed, chunks_sent=sent)


def merge_spoken_text(
    transcript: Iterable[Turn], playbacks: list[TurnPlayback]
) -> list[dict[str, Any]]:
    """Build transcript rows with what actually played attached to agent turns.

    Agent turns get a ``voice`` block ``{interrupted, tts_chunks_sent}`` matched to
    playbacks in fire order. We do NOT fabricate a partial word string from audio
    chunk counts — ``text`` is the full intended utterance; ``voice.interrupted``
    flags when the prospect cut it off. Prospect rows pass through unchanged.
    """
    rows: list[dict[str, Any]] = []
    pb_iter = iter(playbacks)
    for turn in transcript:
        row: dict[str, Any] = json.loads(turn.model_dump_json())
        if turn.role == "agent":
            pb = next(pb_iter, None)
            if pb is not None:
                row["voice"] = {
                    "interrupted": pb.interrupted,
                    "tts_chunks_sent": pb.chunks_sent,
                }
        rows.append(row)
    return rows


def _default_model() -> EnvelopeModel:
    return build_structured_model(Envelope, provider="openai")


def create_app(
    *,
    model_factory: Callable[[], EnvelopeModel] | None = None,
    transcriber_factory: Callable[[], Transcriber] | None = None,
    speaker_factory: Callable[[], Speaker] | None = None,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    silence_timeout: float = DEFAULT_SILENCE_TIMEOUT,
    memory_store: FileMemoryStore | None = None,
) -> FastAPI:
    """Build the voice app. Factories are injectable so tests supply fakes.

    ``memory_store`` backs cross-call memory: a ``/voice?lead_id=...`` connection
    loads that lead's prior state/transcript before the call and saves the updated
    record after. Defaults to a ``FileMemoryStore`` under ``runs/memory``; a call
    with no ``lead_id`` is anonymous and never touches memory.
    """
    app = FastAPI(title="Nerdy voice sales agent (demo)")
    store = memory_store or FileMemoryStore()

    @app.websocket("/voice")
    async def voice_endpoint(ws: WebSocket) -> None:  # pragma: no cover - exercised via TestClient
        await ws.accept()
        lead_id = ws.query_params.get("lead_id") or None
        prior_record = store.load(lead_id) if lead_id else None
        loop = asyncio.get_running_loop()
        inbound: "queue.Queue[Any]" = queue.Queue()
        interrupt = threading.Event()

        def send_audio(chunk: bytes) -> None:
            asyncio.run_coroutine_threadsafe(ws.send_bytes(chunk), loop).result()

        def send_control(message: dict[str, Any]) -> None:
            asyncio.run_coroutine_threadsafe(ws.send_json(message), loop).result()

        channel = WebSocketAudioChannel(
            inbound=inbound,
            interrupt=interrupt,
            send_audio=send_audio,
            send_control=send_control,
            silence_timeout=silence_timeout,
        )
        transcriber = (transcriber_factory or OpenAITranscriber)()
        speaker = (speaker_factory or ElevenLabsSpeaker)()
        model = (model_factory or _default_model)()

        version_full = compute_agent_version(full=True)
        version = version_full[:12]
        def send_transcript(role: str, text: str) -> None:
            send_control({"type": "transcript", "role": role, "text": text})

        driver = VoiceDriver(
            channel=channel,
            transcriber=transcriber,
            speaker=speaker,
            model=model,
            system_prompt=assemble_system_prompt(),
            on_transcript=send_transcript,
            initial_state=seed_state_from_record(prior_record) if prior_record else None,
            prior_transcript=prior_turns_as_turns(prior_record) if prior_record else None,
        )

        async def reader() -> None:
            buffer = bytearray()
            try:
                while True:
                    message = await ws.receive()
                    if message.get("type") == "websocket.disconnect":
                        inbound.put(CLOSE)
                        return
                    data_bytes = message.get("bytes")
                    data_text = message.get("text")
                    if data_bytes is not None:
                        buffer.extend(data_bytes)
                    elif data_text is not None:
                        event = json.loads(data_text)
                        kind = event.get("type")
                        if kind == "end_of_utterance":
                            inbound.put(bytes(buffer))
                            buffer = bytearray()
                        elif kind == "text_utterance":
                            # Text fallback: typed input bypasses STT (str on the queue).
                            inbound.put(str(event.get("text", "")))
                        elif kind == "interrupt":
                            interrupt.set()
                        elif kind == "hangup":
                            inbound.put(CLOSE)
                            return
            except WebSocketDisconnect:
                inbound.put(CLOSE)

        reader_task = asyncio.create_task(reader())
        try:
            result: CallResult = await loop.run_in_executor(None, driver.run)
        finally:
            reader_task.cancel()

        run_dir = make_run_dir(output_dir, version)
        payload = build_result_payload(
            result,
            version=version,
            version_full=version_full,
            lead_id=lead_id,
            prior_call_count=(prior_record.call_count if prior_record else 0)
            if lead_id
            else None,
        )
        rows = merge_spoken_text(result.transcript, driver.playbacks)
        write_artifacts(
            run_dir,
            result.transcript,
            payload,
            version=version,
            version_full=version_full,
            transcript_rows=rows,
        )
        if lead_id:
            store.save(record_after_call(prior_record, lead_id, result))
        try:
            await ws.send_json(
                {
                    "type": "done",
                    "termination_reason": result.termination_reason,
                    "run_dir": str(run_dir),
                    "error": result.error,
                }
            )
            await ws.close()
        except Exception:  # noqa: BLE001 - best-effort close
            logger.debug("voice_endpoint: close after done failed", exc_info=True)

    # Serve the web demo at "/" (same-origin as the WS — getUserMedia + WS both
    # need a secure/same origin). Registered AFTER /voice so the WS route wins.
    web_dir = Path(__file__).resolve().parents[2] / "web"
    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app


# Module-level app for `uvicorn voice.server:app`. Silence timeout is env-tunable
# (VOICE_SILENCE_TIMEOUT seconds) so a paused/quiet caller isn't re-prompted too soon.
app = create_app(
    silence_timeout=float(os.environ.get("VOICE_SILENCE_TIMEOUT", DEFAULT_SILENCE_TIMEOUT))
)
