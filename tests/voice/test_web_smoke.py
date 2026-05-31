"""Browser smoke for the U5f front-end (Playwright, text-fallback path).

Drives the real page against an in-process server wired with fake STT/TTS/agent.
The text-fallback path needs no mic/audio, so it's deterministic in headless
Chromium while still exercising the full client control flow: WS connect, the
listening/speaking_start/speaking_end/transcript/done messages, transcript
rendering, and the outcome-specific terminal state.

Skips cleanly if Playwright or the Chromium build isn't installed.
"""

from __future__ import annotations

import socket
import threading
import time

import pytest

pytest.importorskip("playwright", reason="pytest-playwright not installed")
from playwright.sync_api import sync_playwright  # noqa: E402

import uvicorn  # noqa: E402

from sales_agent.contracts.envelope import Envelope  # noqa: E402
from tests.conftest import FakeStructuredRunnable  # noqa: E402
from tests.voice.conftest import FakeSpeaker, FakeTranscriber  # noqa: E402
from voice.server import create_app  # noqa: E402

BOOKING = [
    {"text": "Hi, this is Hallie!", "events": [], "state_updates": {}},
    {"text": "Got it, math.", "events": [], "state_updates": {"discovery": {"subject": "math"}}},
    {"text": "Booked your trial!", "events": [{"type": "book_trial"}], "state_updates": {"booked": True}},
]


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _agent_factory():
    model = FakeStructuredRunnable(Envelope)
    model.queue_results(BOOKING)
    return model


@pytest.fixture
def live_server(tmp_path):
    app = create_app(
        model_factory=_agent_factory,
        transcriber_factory=FakeTranscriber,
        speaker_factory=FakeSpeaker,
        output_dir=tmp_path,
        silence_timeout=15.0,
    )
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "uvicorn did not start"
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


def test_text_fallback_books_in_browser(live_server):
    try:
        pw = sync_playwright().start()
        browser = pw.chromium.launch()
    except Exception as exc:  # chromium not installed / sandbox
        pytest.skip(f"Chromium unavailable: {exc}")
    try:
        page = browser.new_page()
        page.goto(live_server + "/")
        # Idle screen renders with Hallie's identity.
        assert page.locator(".id .name").inner_text() == "Hallie"

        # Use the text fallback (no mic).
        page.click("#toggletype")
        page.fill("#typeinput", "I need math help")
        page.click("#typebar button[type=submit]")

        # Greeting + our turn render in the transcript.
        page.wait_for_selector("text=Hi, this is Hallie!", timeout=10_000)
        page.wait_for_selector("text=I need math help", timeout=10_000)

        # Second turn drives to the booking.
        page.fill("#typeinput", "yes book it")
        page.click("#typebar button[type=submit]")

        # Terminal state: the booked payoff.
        page.wait_for_selector("#ttitle:has-text('Trial booked!')", timeout=10_000)
        assert page.locator("body").get_attribute("data-state") == "ended"
        assert "outcome-booked" in (page.locator("body").get_attribute("class") or "")
    finally:
        browser.close()
        pw.stop()
