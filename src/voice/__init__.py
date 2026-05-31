"""Voice I/O adapters for the cascade (U5).

Voice wraps the existing text agent: speech in -> ``Transcriber`` -> the unchanged
``run_turn`` -> ``envelope.text`` -> ``Speaker`` -> speech out. Both ends are
narrow protocols (mirroring the ``providers.chat`` seam) so the conversation
driver (U5d) depends on interfaces, not vendors, and the suite runs offline with
fakes. The live adapters lazy-import their SDKs, so importing this package costs
nothing and needs no API keys.
"""

from __future__ import annotations

from voice.speaker import (
    DEFAULT_TTS_MODEL,
    HALLIE_VOICE_ID,
    ElevenLabsSpeaker,
    Speaker,
)
from voice.transcriber import (
    DEFAULT_STT_MODEL,
    OpenAITranscriber,
    Transcriber,
)

__all__ = [
    "Transcriber",
    "OpenAITranscriber",
    "DEFAULT_STT_MODEL",
    "Speaker",
    "ElevenLabsSpeaker",
    "HALLIE_VOICE_ID",
    "DEFAULT_TTS_MODEL",
]
