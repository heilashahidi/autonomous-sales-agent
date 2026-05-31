"""Tests for run_turn: prompt assembly, retry path, and structured-output parsing.

The agent calls an injected structured-output runnable (``FakeStructuredRunnable``
in tests). Each recorded call is a list of LangChain messages: ``calls[i][0]`` is
the SystemMessage, ``calls[i][1]`` the HumanMessage (the assembled user message);
retry attempts append an AIMessage + HumanMessage pair.
"""

from __future__ import annotations

import pytest
from langchain_core.exceptions import OutputParserException

from sales_agent.contracts.envelope import Envelope
from sales_agent.contracts.state import AgentState, DiscoveryFields
from sales_agent.core.turn import (
    MAX_VALIDATION_RETRIES,
    EnvelopeGenerationError,
    Turn,
    run_turn,
)

SYSTEM_PROMPT = "TEST SYSTEM PROMPT (test fixture — not assembled v0_system.md)"


@pytest.fixture
def state() -> AgentState:
    return AgentState()


@pytest.fixture
def empty_transcript() -> list[Turn]:
    return []


def _system_content(model) -> str:
    return model.calls[0][0].content


def _user_content(model) -> str:
    return model.calls[0][1].content


class TestGreetingTurn:
    def test_greeting_turn_produces_envelope(self, agent_model, envelope_factory, state, empty_transcript):
        agent_model.queue_result(envelope_factory(text="Hi, I'm Alex with Nerdy. How can I help?"))
        result = run_turn(None, state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert isinstance(result, Envelope)
        assert "Alex" in result.text

    def test_greeting_turn_user_message_contains_greeting_marker(self, agent_model, envelope_factory, state, empty_transcript):
        agent_model.queue_result(envelope_factory(text="Hi."))
        run_turn(None, state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert "greeting turn" in _user_content(agent_model)


class TestPromptAssembly:
    def test_system_prompt_passed_through_verbatim(self, agent_model, envelope_factory, state, empty_transcript):
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("hello", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert _system_content(agent_model) == SYSTEM_PROMPT

    def test_state_snapshot_appears_in_user_message(self, agent_model, envelope_factory, empty_transcript):
        state = AgentState(discovery=DiscoveryFields(subject="math", grade="7"), objection_surfaced=True)
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("any prospect turn", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        user_content = _user_content(agent_model)
        assert "math" in user_content
        assert "<state>" in user_content
        assert "objection_surfaced" in user_content

    def test_prospect_turn_appears_in_user_message(self, agent_model, envelope_factory, state, empty_transcript):
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("I need help with algebra", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        user_content = _user_content(agent_model)
        assert "I need help with algebra" in user_content
        assert "<latest_prospect_turn>" in user_content

    def test_transcript_rendered_with_role_and_turn_index(self, agent_model, envelope_factory, state):
        transcript = [
            Turn(role="agent", text="Hi, I'm Alex.", turn_index=0),
            Turn(role="prospect", text="Hi, I'm calling about math.", turn_index=1),
        ]
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("What grade is your student?", state, transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        user_content = _user_content(agent_model)
        assert "[Turn 0 agent]" in user_content
        assert "[Turn 1 prospect]" in user_content
        assert "I'm Alex" in user_content


class TestValidationRetry:
    def test_first_attempt_invalid_then_valid_succeeds(self, agent_model, envelope_factory, state, empty_transcript):
        # First attempt: invalid envelope (missing required `text`) → ValidationError → retry.
        agent_model.queue_result({"events": [], "state_updates": {}})
        agent_model.queue_result(envelope_factory(text="recovered after retry"))
        result = run_turn("hello", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert result.text == "recovered after retry"
        assert len(agent_model.calls) == 2

    def test_retry_addendum_added_to_messages_on_second_attempt(self, agent_model, envelope_factory, state, empty_transcript):
        agent_model.queue_result({"events": [], "state_updates": {}})
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("hello", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        second_call = agent_model.calls[1]
        # System + original Human + AI addendum + retry Human.
        assert len(second_call) == 4
        assert second_call[-1].content.lower().count("could not be processed") == 1
        assert second_call[-2].__class__.__name__ == "AIMessage"

    def test_all_retries_exhausted_raises(self, agent_model, state, empty_transcript):
        for _ in range(MAX_VALIDATION_RETRIES + 1):
            agent_model.queue_result({"events": [], "state_updates": {}})
        with pytest.raises(EnvelopeGenerationError) as exc_info:
            run_turn("hello", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert exc_info.value.last_error is not None
        assert len(agent_model.calls) == MAX_VALIDATION_RETRIES + 1

    def test_output_parser_exception_retries(self, agent_model, envelope_factory, state, empty_transcript):
        # A parse failure (model didn't call the tool cleanly) is retryable.
        agent_model.queue_raise(OutputParserException("could not parse tool call"))
        agent_model.queue_result(envelope_factory(text="recovered"))
        result = run_turn("hello", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert result.text == "recovered"
        assert len(agent_model.calls) == 2


class TestExtraFieldRejection:
    def test_envelope_with_unknown_state_key_triggers_retry(self, agent_model, envelope_factory, state, empty_transcript):
        # ADV-1: an envelope with an unknown state_updates key must NOT be accepted.
        agent_model.queue_result(
            {"text": "first attempt", "events": [], "state_updates": {"grade_level": "7"}}
        )
        agent_model.queue_result(
            envelope_factory(text="recovered", state_updates={"discovery": {"grade": "7"}})
        )
        result = run_turn("I'm in grade 7", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert result.text == "recovered"
        assert result.state_updates.discovery is not None
        assert result.state_updates.discovery.grade == "7"


class TestProviderExceptionWrapping:
    def test_provider_error_wraps_as_envelope_generation_error(self, agent_model, state, empty_transcript):
        """Provider/network exceptions must not crash; wrap so the runner records an
        agent_error result instead of a raw traceback."""

        class SimulatedAPIError(Exception):
            pass

        agent_model.queue_raise(SimulatedAPIError("rate limit exceeded"))
        with pytest.raises(EnvelopeGenerationError) as exc_info:
            run_turn("hello", state, empty_transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert "SimulatedAPIError" in str(exc_info.value)
        assert isinstance(exc_info.value.__cause__, SimulatedAPIError)


class TestUserMessageDeduplication:
    def test_latest_prospect_turn_not_duplicated_in_transcript_block(self, agent_model, envelope_factory, state):
        transcript = [
            Turn(role="agent", text="Hi, I'm Alex.", turn_index=0),
            Turn(role="prospect", text="I need math help.", turn_index=1),
        ]
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("I need math help.", state, transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        assert _user_content(agent_model).count("I need math help.") == 1

    def test_non_matching_prospect_turn_still_renders_full_transcript(self, agent_model, envelope_factory, state):
        transcript = [
            Turn(role="agent", text="Hi, I'm Alex.", turn_index=0),
            Turn(role="prospect", text="I need math help.", turn_index=1),
        ]
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("What grade is your student?", state, transcript, agent_model, system_prompt=SYSTEM_PROMPT)
        user_content = _user_content(agent_model)
        assert "I need math help." in user_content
        assert "What grade is your student?" in user_content


class TestTranscriptWindow:
    def test_long_transcript_truncated(self, agent_model, envelope_factory, state):
        transcript = [
            Turn(role="agent" if i % 2 == 0 else "prospect", text=f"turn {i}", turn_index=i)
            for i in range(50)
        ]
        agent_model.queue_result(envelope_factory(text="ok"))
        run_turn("current", state, transcript, agent_model, system_prompt=SYSTEM_PROMPT, transcript_window=10)
        user_content = _user_content(agent_model)
        assert "earlier turn(s) truncated" in user_content
        assert "turn 49" in user_content
        assert "turn 0" not in user_content
        assert "turn 39" not in user_content
