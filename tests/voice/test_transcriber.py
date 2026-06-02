"""Unit tests for the STT adapter (U5c) — fake OpenAI client, no network."""

from __future__ import annotations

import pytest

from tests.voice.conftest import FakeOpenAIClient
from voice.transcriber import DEFAULT_STT_MODEL, OpenAITranscriber, Transcriber


class TestOpenAITranscriber:
    def test_returns_transcript_text(self) -> None:
        client = FakeOpenAIClient(transcript_text="I need math help")
        t = OpenAITranscriber(client=client)
        assert t.transcribe(b"\x00\x01audio") == "I need math help"

    def test_passes_model_and_named_file(self) -> None:
        client = FakeOpenAIClient()
        t = OpenAITranscriber(model="gpt-4o-transcribe", client=client)
        t.transcribe(b"bytes", filename="utt.wav")
        call = client.audio.transcriptions.calls[0]
        assert call["model"] == "gpt-4o-transcribe"
        # The SDK keys decoding off the file name; it must be set, not None.
        assert call["filename"] == "utt.wav"

    def test_default_model_is_gpt4o_transcribe(self) -> None:
        client = FakeOpenAIClient()
        OpenAITranscriber(client=client).transcribe(b"x")
        assert client.audio.transcriptions.calls[0]["model"] == DEFAULT_STT_MODEL

    def test_defaults_to_english_to_curb_hallucinations(self) -> None:
        client = FakeOpenAIClient()
        OpenAITranscriber(client=client).transcribe(b"x")
        assert client.audio.transcriptions.calls[0]["language"] == "en"

    def test_language_can_be_disabled(self) -> None:
        client = FakeOpenAIClient()
        OpenAITranscriber(language=None, client=client).transcribe(b"x")
        assert client.audio.transcriptions.calls[0]["language"] is None

    def test_satisfies_protocol(self) -> None:
        assert isinstance(OpenAITranscriber(client=FakeOpenAIClient()), Transcriber)

    def test_provider_error_propagates(self) -> None:
        class _Boom:
            class audio:  # noqa: N801
                class transcriptions:  # noqa: N801
                    @staticmethod
                    def create(**_: object) -> object:
                        raise RuntimeError("stt 500")

        with pytest.raises(RuntimeError, match="stt 500"):
            OpenAITranscriber(client=_Boom()).transcribe(b"x")
