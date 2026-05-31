"""Text-to-speech: the agent's ``envelope.text`` -> streamed audio chunks.

``Speaker.stream`` yields audio chunks for one utterance so the browser can start
playing before synthesis finishes, and so barge-in can abort cheaply — the driver
just stops consuming (and closes) the iterator, which halts synthesis.

The live implementation is ElevenLabs with voice **Hallie** and the low-latency
``eleven_flash_v2_5`` model. Note: the cascade has the FULL ``envelope.text`` in
hand (structured output can't be token-streamed), so streaming the *audio* over
the SDK's chunked endpoint gives the same latency + abortability that a
bidirectional text-input WebSocket would, without its complexity — revisit only
if we ever stream agent text (the parked ``stream-first-sentence`` TODO).

The ElevenLabs client is injectable so unit tests exercise the adapter with a
fake, no network and no SDK install required (the real client is lazy-imported
only when not injected).
"""

from __future__ import annotations

import os
from typing import Any, Iterator, Protocol, runtime_checkable

# Voice "Hallie" (user-selected). https://elevenlabs.io/app/voice-library?voiceId=...
HALLIE_VOICE_ID = "jpICOesdLlRSc39O1UB5"
DEFAULT_TTS_MODEL = "eleven_flash_v2_5"
DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"


@runtime_checkable
class Speaker(Protocol):
    """Stream audio for one utterance as a sequence of byte chunks."""

    def stream(self, text: str) -> Iterator[bytes]:
        """Yield audio chunks for ``text``. Stop iterating to abort (barge-in)."""
        ...


class ElevenLabsSpeaker:
    """``Speaker`` backed by ElevenLabs streaming TTS.

    Args:
        voice_id: ElevenLabs voice id (default Hallie).
        model: TTS model id (default ``eleven_flash_v2_5`` for low latency).
        output_format: audio container/codec the chunks are encoded in.
        api_key: overrides ``ELEVENLABS_API_KEY`` when building the default client.
        client: inject a pre-built ElevenLabs client (tests / reuse). When
            ``None``, the real ``elevenlabs.client.ElevenLabs`` is lazy-imported
            on first use.
    """

    def __init__(
        self,
        *,
        voice_id: str = HALLIE_VOICE_ID,
        model: str = DEFAULT_TTS_MODEL,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        api_key: str | None = None,
        client: Any | None = None,
    ) -> None:
        self._voice_id = voice_id
        self._model = model
        self._output_format = output_format
        self._api_key = api_key
        self._client = client

    def _ensure_client(self) -> Any:
        if self._client is None:
            from elevenlabs.client import ElevenLabs

            self._client = ElevenLabs(
                api_key=self._api_key or os.environ.get("ELEVENLABS_API_KEY")
            )
        return self._client

    def stream(self, text: str) -> Iterator[bytes]:
        client = self._ensure_client()
        yield from client.text_to_speech.stream(
            text=text,
            voice_id=self._voice_id,
            model_id=self._model,
            output_format=self._output_format,
        )
