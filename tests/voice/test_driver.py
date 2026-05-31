"""Unit tests for the voice driver (U5d) — fully offline via fakes."""

from __future__ import annotations

from tests.voice.conftest import (
    FakeAudioChannel,
    FakeSpeaker,
    FakeTranscriber,
)
from voice.driver import PlaybackResult, VoiceDriver

SYSTEM_PROMPT = "TEST SYSTEM PROMPT"


def _booking_agent_script(agent_model, envelope_factory) -> None:
    """Greeting -> mid discovery -> terminal booking."""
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


def _driver(channel, transcriber, speaker, agent_model) -> VoiceDriver:
    return VoiceDriver(
        channel=channel,
        transcriber=transcriber,
        speaker=speaker,
        model=agent_model,
        system_prompt=SYSTEM_PROMPT,
    )


class TestHappyPath:
    def test_books_and_records_one_playback_per_agent_turn(
        self, agent_model, envelope_factory
    ) -> None:
        _booking_agent_script(agent_model, envelope_factory)
        channel = FakeAudioChannel(listen_script=[b"a1", b"a2"])
        transcriber = FakeTranscriber()
        transcriber.queue_text("I need math help")
        transcriber.queue_text("Yes, book it")
        speaker = FakeSpeaker()
        driver = _driver(channel, transcriber, speaker, agent_model)

        result = driver.run()

        assert result.termination_reason == "booked"
        # One playback per agent turn, in fire order, none interrupted.
        assert [p.text for p in driver.playbacks] == [
            "Hi, this is Hallie!",
            "Got it, math.",
            "Booked your trial!",
        ]
        assert all(not p.interrupted for p in driver.playbacks)
        # Hallie spoke every agent turn.
        assert speaker.spoken == [
            "Hi, this is Hallie!",
            "Got it, math.",
            "Booked your trial!",
        ]

    def test_transcriber_receives_each_utterance(
        self, agent_model, envelope_factory
    ) -> None:
        _booking_agent_script(agent_model, envelope_factory)
        channel = FakeAudioChannel(listen_script=[b"a1", b"a2"])
        transcriber = FakeTranscriber()
        transcriber.queue_text("I need math help")
        transcriber.queue_text("Yes, book it")
        driver = _driver(channel, transcriber, FakeSpeaker(), agent_model)

        driver.run()

        assert [audio for audio, _ in transcriber.calls] == [b"a1", b"a2"]


class TestTranscript:
    def test_on_transcript_fires_for_you_and_hallie_in_order(
        self, agent_model, envelope_factory
    ) -> None:
        _booking_agent_script(agent_model, envelope_factory)
        channel = FakeAudioChannel(listen_script=[b"a1", b"a2"])
        transcriber = FakeTranscriber()
        transcriber.queue_text("I need math help")
        transcriber.queue_text("yes book it")
        seen: list[tuple[str, str]] = []
        driver = VoiceDriver(
            channel=channel,
            transcriber=transcriber,
            speaker=FakeSpeaker(),
            model=agent_model,
            system_prompt=SYSTEM_PROMPT,
            on_transcript=lambda role, text: seen.append((role, text)),
        )

        driver.run()

        # Greeting (hallie) → you → mid (hallie) → you → booking (hallie).
        assert seen == [
            ("hallie", "Hi, this is Hallie!"),
            ("you", "I need math help"),
            ("hallie", "Got it, math."),
            ("you", "yes book it"),
            ("hallie", "Booked your trial!"),
        ]

    def test_transcript_sink_failure_is_swallowed(
        self, agent_model, envelope_factory
    ) -> None:
        agent_model.queue_result(envelope_factory(text="Hi!"))

        def boom(role: str, text: str) -> None:
            raise RuntimeError("ws gone")

        driver = VoiceDriver(
            channel=FakeAudioChannel(listen_script=[None]),
            transcriber=FakeTranscriber(),
            speaker=FakeSpeaker(),
            model=agent_model,
            system_prompt=SYSTEM_PROMPT,
            on_transcript=boom,
        )
        # A failing transcript sink must NOT crash or change termination.
        result = driver.run()
        assert result.termination_reason == "prospect_ended"


class TestTextFallback:
    def test_typed_utterance_bypasses_stt(self, agent_model, envelope_factory) -> None:
        _booking_agent_script(agent_model, envelope_factory)
        # Typed utterances arrive as str on the channel; bytes would go through STT.
        channel = FakeAudioChannel(listen_script=["I need math help", "yes book it"])
        transcriber = FakeTranscriber()  # nothing queued — must NOT be called
        driver = _driver(channel, transcriber, FakeSpeaker(), agent_model)

        result = driver.run()

        assert result.termination_reason == "booked"
        assert transcriber.calls == []  # STT skipped for typed input


class TestBargeIn:
    def test_non_terminal_turn_is_interruptible_and_records_partial(
        self, agent_model, envelope_factory
    ) -> None:
        _booking_agent_script(agent_model, envelope_factory)
        # Barge in on play #1 (the mid agent turn). Greeting=0, mid=1, booking=2.
        channel = FakeAudioChannel(listen_script=[b"a1", b"a2"], interrupt_on={1})
        transcriber = FakeTranscriber()
        transcriber.queue_text("wait")
        transcriber.queue_text("ok book it")
        driver = _driver(channel, transcriber, FakeSpeaker(), agent_model)

        result = driver.run()

        # The interruption does not derail the call — it still books.
        assert result.termination_reason == "booked"
        assert driver.playbacks[1].interrupted is True
        assert driver.playbacks[0].interrupted is False
        assert driver.playbacks[2].interrupted is False

    def test_terminal_turn_is_protected_from_barge_in(
        self, agent_model, envelope_factory
    ) -> None:
        _booking_agent_script(agent_model, envelope_factory)
        # Try to barge in on the terminal booking turn (play #2) — must be ignored.
        channel = FakeAudioChannel(listen_script=[b"a1", b"a2"], interrupt_on={2})
        transcriber = FakeTranscriber()
        transcriber.queue_text("a")
        transcriber.queue_text("b")
        driver = _driver(channel, transcriber, FakeSpeaker(), agent_model)

        result = driver.run()

        assert result.termination_reason == "booked"
        # The terminal turn played NON-interruptibly and ran to completion.
        assert channel.plays[2]["interruptible"] is False
        assert channel.plays[2]["completed"] is True
        assert driver.playbacks[2].interrupted is False


class TestSilenceAndReprompt:
    def test_two_silences_end_call_after_one_reprompt(
        self, agent_model, envelope_factory
    ) -> None:
        agent_model.queue_result(envelope_factory(text="Hi, this is Hallie!"))
        channel = FakeAudioChannel(listen_script=["silence", "silence"])
        speaker = FakeSpeaker()
        driver = _driver(channel, FakeTranscriber(), speaker, agent_model)

        result = driver.run()

        assert result.termination_reason == "prospect_ended"
        # Re-prompt was spoken exactly once...
        assert speaker.spoken.count("Sorry, are you still there?") == 1
        # ...but the re-prompt is NOT an agent turn, so it's not in playbacks.
        assert [p.text for p in driver.playbacks] == ["Hi, this is Hallie!"]

    def test_reprompt_then_speech_continues_the_call(
        self, agent_model, envelope_factory
    ) -> None:
        _booking_agent_script(agent_model, envelope_factory)
        # Silence once, then the prospect speaks and the call proceeds to booking.
        channel = FakeAudioChannel(listen_script=["silence", b"a1", b"a2"])
        transcriber = FakeTranscriber()
        transcriber.queue_text("sorry, math help")
        transcriber.queue_text("yes book it")
        speaker = FakeSpeaker()
        driver = _driver(channel, transcriber, speaker, agent_model)

        result = driver.run()

        assert result.termination_reason == "booked"
        assert speaker.spoken.count("Sorry, are you still there?") == 1


class TestFailureModes:
    def test_stt_error_terminates_agent_error(
        self, agent_model, envelope_factory
    ) -> None:
        agent_model.queue_result(envelope_factory(text="Hi!"))
        channel = FakeAudioChannel(listen_script=[b"a1"])
        transcriber = FakeTranscriber()
        transcriber.queue_raise(RuntimeError("stt network down"))
        driver = _driver(channel, transcriber, FakeSpeaker(), agent_model)

        result = driver.run()

        assert result.termination_reason == "agent_error"
        assert result.error is not None
        assert "RuntimeError" in result.error

    def test_tts_playback_error_terminates_agent_error(
        self, agent_model, envelope_factory
    ) -> None:
        agent_model.queue_result(envelope_factory(text="Hi!"))

        class _BoomChannel:
            def listen(self) -> bytes | None:
                return None

            def play(self, chunks, *, interruptible: bool) -> PlaybackResult:
                raise RuntimeError("speaker socket died")

        driver = _driver(_BoomChannel(), FakeTranscriber(), FakeSpeaker(), agent_model)

        result = driver.run()

        assert result.termination_reason == "agent_error"
        assert result.error is not None
        assert "on_agent_turn raised" in result.error
        assert "speaker socket died" in result.error
