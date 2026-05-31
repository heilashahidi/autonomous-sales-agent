"""Offline fakes for the voice adapters (U5c), mirroring FakeStructuredRunnable.

``FakeTranscriber`` / ``FakeSpeaker`` satisfy the ``Transcriber`` / ``Speaker``
protocols and let the voice driver suite (U5d) run with no network and without the
openai/elevenlabs SDKs installed. ``Fake{OpenAI,ElevenLabs}Client`` stand in for
the vendor SDK clients so the LIVE adapters' call-translation logic is testable in
isolation (inject via ``client=``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator

import pytest


# --- Protocol-level fakes (for the driver, U5d) ----------------------------------


@dataclass
class FakeTranscriber:
    """Queue-backed ``Transcriber``: queue transcripts or exceptions."""

    queue: list[Any] = field(default_factory=list)
    calls: list[tuple[bytes, str]] = field(default_factory=list)

    def queue_text(self, text: str) -> None:
        self.queue.append(("text", text))

    def queue_raise(self, exc: Exception) -> None:
        self.queue.append(("raise", exc))

    def transcribe(self, audio: bytes, *, filename: str = "audio.webm") -> str:
        self.calls.append((audio, filename))
        if not self.queue:
            raise AssertionError("No queued transcript for this call.")
        kind, value = self.queue.pop(0)
        if kind == "raise":
            raise value
        return value


@dataclass
class FakeSpeaker:
    """Records spoken text and yields fixed chunks; tracks abort via consumption."""

    chunks_per_text: int = 3
    spoken: list[str] = field(default_factory=list)
    chunks_yielded: int = 0
    aborted: bool = False

    def stream(self, text: str) -> Iterator[bytes]:
        self.spoken.append(text)
        try:
            for i in range(self.chunks_per_text):
                self.chunks_yielded += 1
                yield f"{text}:chunk{i}".encode("utf-8")
        except GeneratorExit:
            # Caller stopped consuming (barge-in) before the last chunk.
            self.aborted = True
            raise


# --- Vendor-SDK client fakes (for the LIVE adapters, U5c) ------------------------


@dataclass
class _FakeTranscriptions:
    text: str
    calls: list[dict[str, Any]] = field(default_factory=list)

    def create(self, *, model: str, file: Any) -> Any:
        self.calls.append({"model": model, "filename": getattr(file, "name", None)})

        class _Resp:
            pass

        resp = _Resp()
        resp.text = self.text
        return resp


@dataclass
class FakeOpenAIClient:
    """Stand-in for ``openai.OpenAI`` exposing ``audio.transcriptions.create``."""

    transcript_text: str = "hello from STT"

    def __post_init__(self) -> None:
        self.audio = type(
            "_Audio", (), {"transcriptions": _FakeTranscriptions(self.transcript_text)}
        )()


@dataclass
class _FakeTextToSpeech:
    chunks: list[bytes]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def stream(
        self, *, text: str, voice_id: str, model_id: str, output_format: str
    ) -> Iterator[bytes]:
        self.calls.append(
            {
                "text": text,
                "voice_id": voice_id,
                "model_id": model_id,
                "output_format": output_format,
            }
        )
        yield from self.chunks


@dataclass
class FakeElevenLabsClient:
    """Stand-in for ``elevenlabs.client.ElevenLabs`` exposing text_to_speech.stream."""

    chunks: list[bytes] = field(default_factory=lambda: [b"a", b"b", b"c"])

    def __post_init__(self) -> None:
        self.text_to_speech = _FakeTextToSpeech(self.chunks)


@pytest.fixture
def fake_transcriber() -> FakeTranscriber:
    return FakeTranscriber()


@pytest.fixture
def fake_speaker() -> FakeSpeaker:
    return FakeSpeaker()
