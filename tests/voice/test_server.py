"""Tests for the voice WebSocket server (U5e).

Channel + merge are unit-tested with no event loop; the endpoint is exercised
end-to-end through FastAPI's TestClient with fake STT/TTS/agent (no network).
"""

from __future__ import annotations

import json
import queue
import threading

import pytest
from fastapi.testclient import TestClient

from sales_agent.core.turn import Turn
from tests.voice.conftest import FakeSpeaker, FakeTranscriber
from voice.driver import SilenceTimeout, TurnPlayback
from voice.server import (
    CLOSE,
    WebSocketAudioChannel,
    create_app,
    merge_spoken_text,
)


def _channel(inbound, interrupt, *, silence_timeout=5.0):
    sent_audio: list[bytes] = []
    controls: list[dict] = []
    ch = WebSocketAudioChannel(
        inbound=inbound,
        interrupt=interrupt,
        send_audio=sent_audio.append,
        send_control=controls.append,
        silence_timeout=silence_timeout,
    )
    return ch, sent_audio, controls


class TestWebSocketAudioChannelListen:
    def test_returns_utterance_bytes_and_emits_listening(self) -> None:
        q: queue.Queue = queue.Queue()
        q.put(b"hello-audio")
        ch, _audio, controls = _channel(q, threading.Event())
        assert ch.listen() == b"hello-audio"
        assert {"type": "listening"} in controls

    def test_close_sentinel_returns_none(self) -> None:
        q: queue.Queue = queue.Queue()
        q.put(CLOSE)
        ch, _a, _c = _channel(q, threading.Event())
        assert ch.listen() is None

    def test_empty_queue_raises_silence_timeout(self) -> None:
        ch, _a, _c = _channel(queue.Queue(), threading.Event(), silence_timeout=0.05)
        with pytest.raises(SilenceTimeout):
            ch.listen()


class TestWebSocketAudioChannelPlay:
    def test_sends_all_chunks_and_brackets_with_controls(self) -> None:
        ch, audio, controls = _channel(queue.Queue(), threading.Event())
        result = ch.play([b"a", b"b", b"c"], interruptible=True)
        assert audio == [b"a", b"b", b"c"]
        assert result.completed is True
        assert result.chunks_sent == 3
        assert controls[0] == {"type": "speaking_start"}
        assert controls[-1] == {"type": "speaking_end", "interrupted": False}

    def test_barge_in_mid_stream_stops_and_flags_interrupted(self) -> None:
        interrupt = threading.Event()
        ch, audio, controls = _channel(queue.Queue(), interrupt)

        def chunks():
            yield b"1"
            interrupt.set()  # prospect barges in after the first chunk
            yield b"2"
            yield b"3"

        result = ch.play(chunks(), interruptible=True)
        assert audio == [b"1"]  # second chunk pulled but not sent
        assert result.completed is False
        assert controls[-1] == {"type": "speaking_end", "interrupted": True}

    def test_non_interruptible_ignores_barge_in(self) -> None:
        interrupt = threading.Event()
        ch, audio, _c = _channel(queue.Queue(), interrupt)

        def chunks():
            yield b"1"
            interrupt.set()
            yield b"2"

        result = ch.play(chunks(), interruptible=False)
        assert audio == [b"1", b"2"]
        assert result.completed is True

    def test_stale_interrupt_cleared_at_turn_start(self) -> None:
        interrupt = threading.Event()
        interrupt.set()  # leftover from a previous turn
        ch, audio, _c = _channel(queue.Queue(), interrupt)
        result = ch.play([b"a", b"b"], interruptible=True)
        assert result.completed is True
        assert audio == [b"a", b"b"]


class TestMergeSpokenText:
    def test_agent_rows_get_voice_block_in_order(self) -> None:
        transcript = [
            Turn(role="agent", text="hi", turn_index=0),
            Turn(role="prospect", text="hello", turn_index=1),
            Turn(role="agent", text="booked", turn_index=2),
        ]
        playbacks = [
            TurnPlayback(text="hi", interrupted=False, chunks_sent=3),
            TurnPlayback(text="booked", interrupted=True, chunks_sent=1),
        ]
        rows = merge_spoken_text(transcript, playbacks)
        assert rows[0]["voice"] == {"interrupted": False, "tts_chunks_sent": 3}
        assert "voice" not in rows[1]  # prospect row untouched
        assert rows[1]["text"] == "hello"
        assert rows[2]["voice"] == {"interrupted": True, "tts_chunks_sent": 1}


# --- End-to-end through TestClient ----------------------------------------------


def _booking_script(agent_model, envelope_factory) -> None:
    agent_model.queue_results(
        [
            envelope_factory(text="Hi, this is Hallie!"),
            envelope_factory(
                text="Got it, math.", state_updates={"discovery": {"subject": "math"}}
            ),
            envelope_factory(
                text="Booked your trial!",
                events=[{"type": "book_trial"}],
                state_updates={"booked": True},
            ),
        ]
    )


def _wait_for(ws, target: str) -> dict:
    """Drain messages (ignoring binary audio) until a control of ``target`` type."""
    while True:
        msg = ws.receive()
        if msg["type"] == "websocket.close":
            raise AssertionError(f"socket closed before '{target}'")
        text = msg.get("text")
        if text is None:
            continue  # audio frame
        data = json.loads(text)
        kind = data.get("type")
        if kind == target:
            return data
        if kind == "done" and target != "done":
            raise AssertionError(f"got 'done' while waiting for '{target}': {data}")


class TestEndToEnd:
    def test_full_booking_round_trip_writes_artifacts(
        self, tmp_path, agent_model, envelope_factory
    ) -> None:
        _booking_script(agent_model, envelope_factory)
        transcriber = FakeTranscriber()
        transcriber.queue_text("I need math help")
        transcriber.queue_text("yes book it")
        speaker = FakeSpeaker()

        app = create_app(
            model_factory=lambda: agent_model,
            transcriber_factory=lambda: transcriber,
            speaker_factory=lambda: speaker,
            output_dir=tmp_path,
            silence_timeout=5.0,
        )
        client = TestClient(app)

        with client.websocket_connect("/voice") as ws:
            _wait_for(ws, "listening")  # greeting played, now listening
            ws.send_bytes(b"audio-1")
            ws.send_text(json.dumps({"type": "end_of_utterance"}))
            _wait_for(ws, "listening")  # mid turn played, listening again
            ws.send_bytes(b"audio-2")
            ws.send_text(json.dumps({"type": "end_of_utterance"}))
            done = _wait_for(ws, "done")  # terminal booking turn played, then done

        assert done["termination_reason"] == "booked"
        assert done["error"] is None

        # Hallie spoke all three agent turns.
        assert speaker.spoken == [
            "Hi, this is Hallie!",
            "Got it, math.",
            "Booked your trial!",
        ]

        # Artifacts written, with spoken_text merged onto agent rows.
        run_dir = tmp_path / done["run_dir"].split("/")[-1]
        assert (run_dir / "result.json").exists()
        rows = [
            json.loads(line)
            for line in (run_dir / "transcript.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        agent_rows = [r for r in rows if r["role"] == "agent"]
        assert len(agent_rows) == 3
        assert all("voice" in r for r in agent_rows)

    def test_transcript_messages_stream_to_client(
        self, tmp_path, agent_model, envelope_factory
    ) -> None:
        _booking_script(agent_model, envelope_factory)
        transcriber = FakeTranscriber()
        transcriber.queue_text("I need math help")
        transcriber.queue_text("yes book it")
        app = create_app(
            model_factory=lambda: agent_model,
            transcriber_factory=lambda: transcriber,
            speaker_factory=FakeSpeaker,
            output_dir=tmp_path,
            silence_timeout=5.0,
        )
        client = TestClient(app)
        transcripts: list[tuple[str, str]] = []

        def drain_collecting_transcripts(ws, target: str) -> dict:
            while True:
                msg = ws.receive()
                if msg["type"] == "websocket.close":
                    raise AssertionError(f"closed before {target}")
                text = msg.get("text")
                if text is None:
                    continue
                data = json.loads(text)
                if data.get("type") == "transcript":
                    transcripts.append((data["role"], data["text"]))
                elif data.get("type") == target:
                    return data

        with client.websocket_connect("/voice") as ws:
            drain_collecting_transcripts(ws, "listening")
            ws.send_bytes(b"audio-1")
            ws.send_text(json.dumps({"type": "end_of_utterance"}))
            drain_collecting_transcripts(ws, "listening")
            ws.send_bytes(b"audio-2")
            ws.send_text(json.dumps({"type": "end_of_utterance"}))
            drain_collecting_transcripts(ws, "done")

        assert ("hallie", "Hi, this is Hallie!") in transcripts
        assert ("you", "I need math help") in transcripts
        assert ("hallie", "Booked your trial!") in transcripts

    def test_text_fallback_drives_conversation_without_audio(
        self, tmp_path, agent_model, envelope_factory
    ) -> None:
        _booking_script(agent_model, envelope_factory)
        # No transcriber queue: typed input must bypass STT entirely.
        app = create_app(
            model_factory=lambda: agent_model,
            transcriber_factory=FakeTranscriber,
            speaker_factory=FakeSpeaker,
            output_dir=tmp_path,
            silence_timeout=5.0,
        )
        client = TestClient(app)
        with client.websocket_connect("/voice") as ws:
            _wait_for(ws, "listening")
            ws.send_text(json.dumps({"type": "text_utterance", "text": "I need math help"}))
            _wait_for(ws, "listening")
            ws.send_text(json.dumps({"type": "text_utterance", "text": "yes book it"}))
            done = _wait_for(ws, "done")
        assert done["termination_reason"] == "booked"

    def test_hangup_before_speaking_ends_prospect_ended(
        self, tmp_path, agent_model, envelope_factory
    ) -> None:
        # Only a greeting; the prospect hangs up instead of replying.
        agent_model.queue_result(envelope_factory(text="Hi, this is Hallie!"))
        app = create_app(
            model_factory=lambda: agent_model,
            transcriber_factory=FakeTranscriber,
            speaker_factory=FakeSpeaker,
            output_dir=tmp_path,
            silence_timeout=5.0,
        )
        client = TestClient(app)
        with client.websocket_connect("/voice") as ws:
            _wait_for(ws, "listening")
            ws.send_text(json.dumps({"type": "hangup"}))
            done = _wait_for(ws, "done")
        assert done["termination_reason"] == "prospect_ended"
