# Voice demo (U5f)

Real-time voice conversation with **Hallie**, the Nerdy learning advisor. The
browser captures the mic, streams audio to the FastAPI WebSocket server, and plays
Hallie's reply (ElevenLabs). Barge-in, a live transcript, and a type-instead
fallback are built in. Design: see `../DESIGN.md`.

## Run locally

```bash
# 1. Install (once) — picks up fastapi/uvicorn/openai/elevenlabs
pip install -e .

# 2. Keys in .env (gitignored)
#    OPENAI_API_KEY=...        # agent brain + speech-to-text
#    ELEVENLABS_API_KEY=...     # Hallie's voice
set -a; source .env; set +a

# 3. Serve (page + WebSocket are same-origin)
uvicorn voice.server:app --host 0.0.0.0 --port 8000

# 4. Open http://localhost:8000/  → click "Start the conversation", allow the mic.
```

`localhost` counts as a secure origin, so `getUserMedia` (mic) works without HTTPS.
On a deployed host you need HTTPS — see the Railway note in `../TODOS.md` (P2).

No microphone? Click **Type instead** — typed turns drive the same agent.

## Test

```bash
pytest tests/voice                      # offline unit + WS integration tests
playwright install chromium             # once, for the browser smoke
pytest tests/voice/test_web_smoke.py    # headless browser smoke (text-fallback path)
```
