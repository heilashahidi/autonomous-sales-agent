"""Tests for run_turn: prompt assembly, retry path, and tool-use parsing."""

from __future__ import annotations

import pytest

from sales_agent.contracts.envelope import Envelope
from sales_agent.contracts.state import AgentState, DiscoveryFields
from sales_agent.core.turn import (
    DEFAULT_MODEL,
    MAX_VALIDATION_RETRIES,
    TOOL_NAME,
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


class TestGreetingTurn:
    def test_greeting_turn_produces_envelope(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope(
            envelope_factory(text="Hi, I'm Alex with Nerdy. How can I help?")
        )

        result = run_turn(
            None,
            state,
            empty_transcript,
            mock_anthropic_client,
            system_prompt=SYSTEM_PROMPT,
        )

        assert isinstance(result, Envelope)
        assert "Alex" in result.text

    def test_greeting_turn_user_message_contains_greeting_marker(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="Hi."))

        run_turn(
            None, state, empty_transcript, mock_anthropic_client, system_prompt=SYSTEM_PROMPT
        )

        call = mock_anthropic_client.messages.calls[0]
        user_content = call["messages"][0]["content"]
        assert "greeting turn" in user_content


class TestPromptAssembly:
    def test_system_prompt_passed_through_verbatim(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "hello",
            state,
            empty_transcript,
            mock_anthropic_client,
            system_prompt=SYSTEM_PROMPT,
        )

        call = mock_anthropic_client.messages.calls[0]
        assert call["system"] == SYSTEM_PROMPT

    def test_state_snapshot_appears_in_user_message(
        self,
        mock_anthropic_client,
        envelope_factory,
        empty_transcript,
    ) -> None:
        state = AgentState(
            discovery=DiscoveryFields(subject="math", grade="7"),
            objection_surfaced=True,
        )
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "any prospect turn",
            state,
            empty_transcript,
            mock_anthropic_client,
            system_prompt=SYSTEM_PROMPT,
        )

        user_content = mock_anthropic_client.messages.calls[0]["messages"][0]["content"]
        assert "math" in user_content
        assert "<state>" in user_content
        # The whole state object is serialized — verify a boolean flag too.
        assert "objection_surfaced" in user_content

    def test_prospect_turn_appears_in_user_message(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "I need help with algebra",
            state,
            empty_transcript,
            mock_anthropic_client,
            system_prompt=SYSTEM_PROMPT,
        )

        user_content = mock_anthropic_client.messages.calls[0]["messages"][0]["content"]
        assert "I need help with algebra" in user_content
        assert "<latest_prospect_turn>" in user_content

    def test_transcript_rendered_with_role_and_turn_index(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
    ) -> None:
        transcript = [
            Turn(role="agent", text="Hi, I'm Alex.", turn_index=0),
            Turn(role="prospect", text="Hi, I'm calling about math.", turn_index=1),
        ]
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "What grade is your student?",
            state,
            transcript,
            mock_anthropic_client,
            system_prompt=SYSTEM_PROMPT,
        )

        user_content = mock_anthropic_client.messages.calls[0]["messages"][0]["content"]
        assert "[Turn 0 agent]" in user_content
        assert "[Turn 1 prospect]" in user_content
        assert "I'm Alex" in user_content


class TestToolConfiguration:
    def test_single_tool_named_emit_envelope(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "hello", state, empty_transcript, mock_anthropic_client, system_prompt=SYSTEM_PROMPT
        )

        call = mock_anthropic_client.messages.calls[0]
        assert len(call["tools"]) == 1
        assert call["tools"][0]["name"] == TOOL_NAME

    def test_tool_choice_forces_tool_use(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "hello", state, empty_transcript, mock_anthropic_client, system_prompt=SYSTEM_PROMPT
        )

        call = mock_anthropic_client.messages.calls[0]
        assert call["tool_choice"] == {"type": "tool", "name": TOOL_NAME}

    def test_default_model_is_claude_sonnet_4_6(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "hello", state, empty_transcript, mock_anthropic_client, system_prompt=SYSTEM_PROMPT
        )

        assert mock_anthropic_client.messages.calls[0]["model"] == DEFAULT_MODEL
        assert DEFAULT_MODEL == "claude-sonnet-4-6"


class TestValidationRetry:
    def test_first_attempt_invalid_then_valid_succeeds(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        # First attempt: invalid envelope (missing text).
        mock_anthropic_client.queue_envelope({"events": [], "state_updates": {}})
        # Second attempt: valid.
        mock_anthropic_client.queue_envelope(
            envelope_factory(text="recovered after retry")
        )

        result = run_turn(
            "hello", state, empty_transcript, mock_anthropic_client, system_prompt=SYSTEM_PROMPT
        )

        assert result.text == "recovered after retry"
        assert len(mock_anthropic_client.messages.calls) == 2

    def test_retry_addendum_added_to_messages_on_second_attempt(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        mock_anthropic_client.queue_envelope({"events": [], "state_updates": {}})
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "hello", state, empty_transcript, mock_anthropic_client, system_prompt=SYSTEM_PROMPT
        )

        second_call = mock_anthropic_client.messages.calls[1]
        # Original user message + assistant addendum + retry user message.
        assert len(second_call["messages"]) == 3
        assert second_call["messages"][-1]["role"] == "user"
        assert "schema validation" in second_call["messages"][-1]["content"].lower()

    def test_all_retries_exhausted_raises(
        self,
        mock_anthropic_client,
        state,
        empty_transcript,
    ) -> None:
        # All MAX_VALIDATION_RETRIES + 1 attempts return invalid envelopes.
        for _ in range(MAX_VALIDATION_RETRIES + 1):
            mock_anthropic_client.queue_envelope({"events": [], "state_updates": {}})

        with pytest.raises(EnvelopeGenerationError) as exc_info:
            run_turn(
                "hello",
                state,
                empty_transcript,
                mock_anthropic_client,
                system_prompt=SYSTEM_PROMPT,
            )

        assert exc_info.value.last_error is not None
        assert len(mock_anthropic_client.messages.calls) == MAX_VALIDATION_RETRIES + 1


class TestExtraFieldRejection:
    def test_envelope_with_unknown_state_key_triggers_retry(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
        empty_transcript,
    ) -> None:
        # ADV-1: an envelope with an unknown state_updates key must NOT be accepted.
        mock_anthropic_client.queue_envelope(
            {
                "text": "first attempt",
                "events": [],
                "state_updates": {"grade_level": "7"},  # typo: should be discovery.grade
            }
        )
        mock_anthropic_client.queue_envelope(
            envelope_factory(
                text="recovered",
                state_updates={"discovery": {"grade": "7"}},
            )
        )

        result = run_turn(
            "I'm in grade 7",
            state,
            empty_transcript,
            mock_anthropic_client,
            system_prompt=SYSTEM_PROMPT,
        )

        assert result.text == "recovered"
        assert result.state_updates.discovery is not None
        assert result.state_updates.discovery.grade == "7"


class TestTranscriptWindow:
    def test_long_transcript_truncated(
        self,
        mock_anthropic_client,
        envelope_factory,
        state,
    ) -> None:
        transcript = [
            Turn(role="agent" if i % 2 == 0 else "prospect", text=f"turn {i}", turn_index=i)
            for i in range(50)
        ]
        mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        run_turn(
            "current",
            state,
            transcript,
            mock_anthropic_client,
            system_prompt=SYSTEM_PROMPT,
            transcript_window=10,
        )

        user_content = mock_anthropic_client.messages.calls[0]["messages"][0]["content"]
        assert "earlier turn(s) truncated" in user_content
        # Most recent turn should appear.
        assert "turn 49" in user_content
        # Oldest turns should not.
        assert "turn 0" not in user_content
        assert "turn 39" not in user_content
