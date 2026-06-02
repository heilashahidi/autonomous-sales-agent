"""Speech-to-text: prospect audio -> text for ``run_turn``.

``Transcriber`` is the narrow protocol the voice driver depends on. The live
implementation wraps OpenAI's transcription API (default ``gpt-4o-transcribe``).
We use the simple one-shot (chunked) call — one utterance of audio in, one
transcript out — not streaming partials: it is the boring, debuggable path, and
because callers depend only on the protocol, swapping in a streaming transcriber
later needs no driver change (U5 plan, perf section).

The OpenAI client is injectable so unit tests exercise the adapter's
call-translation logic with a fake, with no network and without the SDK
installed (the real client is lazy-imported only when not injected).
"""

from __future__ import annotations

import io
import os
from typing import Any, Protocol, runtime_checkable

DEFAULT_STT_MODEL = "gpt-4o-transcribe"


@runtime_checkable
class Transcriber(Protocol):
    """Turn one utterance of audio into text."""

    def transcribe(self, audio: bytes, *, filename: str = "audio.webm") -> str:
        """Return the transcript of ``audio``.

        ``filename`` carries the container hint (extension) the STT API uses to
        pick a decoder; the byte payload is the recorded utterance.
        """
        ...


class OpenAITranscriber:
    """``Transcriber`` backed by OpenAI's transcription API.

    Args:
        model: transcription model id (default ``gpt-4o-transcribe``).
        api_key: overrides ``OPENAI_API_KEY`` when building the default client.
        client: inject a pre-built OpenAI client (tests / reuse). When ``None``,
            the real ``openai.OpenAI`` is lazy-imported on first use.
    """

    def __init__(
        self,
        *,
        model: str = DEFAULT_STT_MODEL,
        language: str | None = "en",
        api_key: str | None = None,
        client: Any | None = None,
    ) -> None:
        self._model = model
        self._language = language
        self._api_key = api_key
        self._client = client

    def _ensure_client(self) -> Any:
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=self._api_key or os.environ.get("OPENAI_API_KEY")
            )
        return self._client

    def transcribe(self, audio: bytes, *, filename: str = "audio.webm") -> str:
        client = self._ensure_client()
        # The SDK keys the decoder off the file's name; a bare BytesIO has none,
        # so set it explicitly from the caller's container hint.
        buffer = io.BytesIO(audio)
        buffer.name = filename
        # Pin the language (default English). Auto-detect on near-silent audio is the
        # main source of foreign-language hallucinations ("谢谢", "Sofort", Georgian);
        # forcing the language suppresses them and stops the agent offering to switch.
        kwargs: dict[str, Any] = {"model": self._model, "file": buffer}
        if self._language:
            kwargs["language"] = self._language
        response = client.audio.transcriptions.create(**kwargs)
        return response.text
