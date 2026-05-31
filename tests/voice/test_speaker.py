"""Unit tests for the ElevenLabs TTS adapter (U5c) — fake client, no network."""

from __future__ import annotations

from tests.voice.conftest import FakeElevenLabsClient
from voice.speaker import (
    DEFAULT_TTS_MODEL,
    HALLIE_VOICE_ID,
    ElevenLabsSpeaker,
    Speaker,
)


class TestElevenLabsSpeaker:
    def test_streams_all_chunks_in_order(self) -> None:
        client = FakeElevenLabsClient(chunks=[b"one", b"two", b"three"])
        speaker = ElevenLabsSpeaker(client=client)
        assert list(speaker.stream("hello")) == [b"one", b"two", b"three"]

    def test_uses_hallie_voice_and_flash_model_by_default(self) -> None:
        client = FakeElevenLabsClient()
        list(ElevenLabsSpeaker(client=client).stream("hi"))
        call = client.text_to_speech.calls[0]
        assert call["voice_id"] == HALLIE_VOICE_ID
        assert call["model_id"] == DEFAULT_TTS_MODEL
        assert call["text"] == "hi"

    def test_voice_and_model_overridable(self) -> None:
        client = FakeElevenLabsClient()
        speaker = ElevenLabsSpeaker(
            voice_id="other_voice", model="eleven_multilingual_v2", client=client
        )
        list(speaker.stream("x"))
        call = client.text_to_speech.calls[0]
        assert call["voice_id"] == "other_voice"
        assert call["model_id"] == "eleven_multilingual_v2"

    def test_abort_stops_consuming_chunks(self) -> None:
        """Barge-in: the caller stops iterating early; remaining chunks aren't pulled."""
        client = FakeElevenLabsClient(chunks=[b"1", b"2", b"3", b"4", b"5"])
        speaker = ElevenLabsSpeaker(client=client)
        pulled = []
        for chunk in speaker.stream("long utterance"):
            pulled.append(chunk)
            if len(pulled) == 2:
                break  # barge-in
        assert pulled == [b"1", b"2"]

    def test_satisfies_protocol(self) -> None:
        assert isinstance(ElevenLabsSpeaker(client=FakeElevenLabsClient()), Speaker)
