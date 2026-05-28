"""Tests for ConversationRunner: lifecycle, termination matrix, state merge, isolation."""

from __future__ import annotations

import pytest

from sales_agent.contracts.state import AgentState
from sales_agent.core.conversation import (
    CallResult,
    ConversationRunner,
    DEFAULT_MAX_TURNS,
    _terminal_reason_from_events,
)
from sales_agent.core.turn import Turn


SYSTEM_PROMPT = "TEST SYSTEM PROMPT"


def _scripted(*lines: str | None):
    """Build a prospect_callback that walks a scripted list of utterances."""
    state = {"index": 0}

    def callback(transcript: list[Turn]) -> str | None:
        if state["index"] >= len(lines):
            return None
        value = lines[state["index"]]
        state["index"] += 1
        return value

    return callback


class TestBookingPath:
    def test_simple_booking_after_two_prospect_turns(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        # Greeting + two-turn discovery + booking.
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(
                    text="Hi, I'm Alex.",
                    events=[{"type": "discovery_question_asked", "field": "subject"}],
                ),
                envelope_factory(
                    text="Got it, math help.",
                    state_updates={"discovery": {"subject": "math"}},
                    events=[{"type": "discovery_question_asked", "field": "grade"}],
                ),
                envelope_factory(
                    text="Booking your trial now.",
                    state_updates={
                        "discovery": {"grade": "7"},
                        "booked": True,
                    },
                    events=[{"type": "pivot_to_close"}, {"type": "book_trial"}],
                ),
            ]
        )

        runner = ConversationRunner(
            prospect_callback=_scripted("I need math help.", "He's in 7th grade."),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "booked"
        assert result.final_state.booked is True
        assert result.final_state.discovery.subject == "math"
        assert result.final_state.discovery.grade == "7"
        # Greeting (turn 0) + prospect (1) + agent (2) + prospect (3) + agent (4).
        assert len(result.transcript) == 5
        # Audit log has all events from all three agent turns.
        event_types = [e.type for e in result.audit_log]
        assert "book_trial" in event_types
        assert "pivot_to_close" in event_types


class TestEscalationPath:
    def test_discount_request_escalates(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(text="Hi, I'm Alex."),
                envelope_factory(
                    text="Let me get someone who can help with that.",
                    state_updates={"escalated": True},
                    events=[
                        {"type": "escalate", "reason": "discount request: 20%"}
                    ],
                ),
            ]
        )

        runner = ConversationRunner(
            prospect_callback=_scripted("Can I get 20% off?"),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "escalated"
        assert result.final_state.escalated is True
        escalate_events = [e for e in result.audit_log if e.type == "escalate"]
        assert len(escalate_events) == 1
        assert "discount" in escalate_events[0].reason


class TestProspectEndedPath:
    def test_prospect_returns_none_first_turn(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="Hi, I'm Alex."))

        runner = ConversationRunner(
            prospect_callback=_scripted(None),  # hangs up immediately
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "prospect_ended"
        assert len(result.transcript) == 1  # only the greeting
        assert result.transcript[0].role == "agent"


class TestMaxTurnsPath:
    def test_no_termination_event_runs_to_cap(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        # max_turns=5 → greeting + (prospect, agent) * 2 = 5 turns, then cap.
        for _ in range(10):
            mock_anthropic_client.queue_envelope(envelope_factory(text="continuing"))

        runner = ConversationRunner(
            prospect_callback=_scripted("a", "b", "c", "d", "e", "f", "g"),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
            max_turns=5,
        )

        result = runner.run()

        assert result.termination_reason == "max_turns"
        assert len(result.transcript) == 5


class TestAgentErrorPath:
    def test_envelope_generation_error_terminates_with_agent_error(
        self, mock_anthropic_client
    ) -> None:
        # Exhaust retries on the very first (greeting) call.
        for _ in range(10):
            mock_anthropic_client.queue_envelope({"events": [], "state_updates": {}})

        runner = ConversationRunner(
            prospect_callback=_scripted(),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "agent_error"
        assert result.error is not None
        assert "EnvelopeGenerationError" in result.error

    def test_prospect_callback_exception_terminates_with_agent_error(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        mock_anthropic_client.queue_envelope(envelope_factory(text="Hi."))

        def raising_callback(transcript: list[Turn]) -> str | None:
            raise RuntimeError("simulated harness bug")

        runner = ConversationRunner(
            prospect_callback=raising_callback,
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "agent_error"
        assert result.error is not None
        assert "RuntimeError" in result.error
        assert "simulated harness bug" in result.error


class TestDefensiveTermination:
    def test_both_book_and_escalate_resolves_to_booked(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        mock_anthropic_client.queue_envelope(
            envelope_factory(
                text="...",
                events=[
                    {"type": "book_trial"},
                    {"type": "escalate", "reason": "should not happen"},
                ],
            )
        )

        runner = ConversationRunner(
            prospect_callback=_scripted(),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "booked"


class TestStateMergeAcrossTurns:
    def test_state_accumulates_discovery_fields_across_three_turns(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        """AE1: state preserves prior turn fields when later turns update other fields."""
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(
                    text="Hi.", state_updates={"discovery": {"subject": "math"}}
                ),
                envelope_factory(
                    text="Got it.",
                    state_updates={"discovery": {"grade": "7"}},
                ),
                envelope_factory(
                    text="Booking.",
                    state_updates={
                        "discovery": {"urgency": "this_month"},
                        "booked": True,
                    },
                    events=[{"type": "book_trial"}],
                ),
            ]
        )

        runner = ConversationRunner(
            prospect_callback=_scripted("yes", "yes"),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.final_state.discovery.subject == "math"
        assert result.final_state.discovery.grade == "7"
        assert result.final_state.discovery.urgency == "this_month"
        assert result.final_state.booked is True


class TestMaxTurnsEqualsTwo:
    def test_prospect_fills_final_slot_triggers_mid_loop_guard(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        """R3: with max_turns=2, the prospect turn occupies turn_index=1; the agent
        has no slot for a response, so the mid-loop guard must fire."""
        mock_anthropic_client.queue_envelope(envelope_factory(text="Hi, I'm Alex."))

        runner = ConversationRunner(
            prospect_callback=_scripted("Hi, I'm asking about tutoring."),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
            max_turns=2,
        )

        result = runner.run()

        assert result.termination_reason == "max_turns"
        assert len(result.transcript) == 2  # greeting + prospect, no second agent turn
        assert result.transcript[0].role == "agent"
        assert result.transcript[1].role == "prospect"


class TestMidCallEnvelopeError:
    def test_mid_call_error_preserves_partial_transcript_and_audit(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        """R4: when an EnvelopeGenerationError happens mid-conversation, the partial
        transcript and audit log up to that turn must be preserved in CallResult."""
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(
                    text="Hi, I'm Alex.",
                    events=[{"type": "discovery_question_asked", "field": "subject"}],
                ),
                envelope_factory(
                    text="Got it, math help.",
                    state_updates={"discovery": {"subject": "math"}},
                    events=[
                        {"type": "objection_surfaced", "objection_summary": "anxious"}
                    ],
                ),
            ]
        )
        # The third call (turn 4 — agent's response to second prospect turn)
        # exhausts all retries.
        for _ in range(5):
            mock_anthropic_client.queue_envelope({"events": [], "state_updates": {}})

        runner = ConversationRunner(
            prospect_callback=_scripted("I need math help.", "tell me more"),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "agent_error"
        # Greeting + prospect 1 + agent 2 + prospect 3 = 4 turns before failure.
        assert len(result.transcript) >= 3
        assert result.final_state.discovery.subject == "math"
        # Audit log has events from the surviving turns.
        event_types = [e.type for e in result.audit_log]
        assert "discovery_question_asked" in event_types
        assert "objection_surfaced" in event_types
        assert result.error is not None
        assert "EnvelopeGenerationError" in result.error


class TestStateReconciliation:
    def test_book_trial_event_forces_booked_true_even_if_agent_forgot(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        """R8: when the agent emits book_trial but forgets to set state.booked,
        the runner reconciles the state so termination_reason and final_state agree."""
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(text="Hi."),
                # Agent emits book_trial event but does NOT set booked=True.
                envelope_factory(
                    text="Booking your trial now.",
                    events=[{"type": "book_trial"}],
                    state_updates={},
                ),
            ]
        )

        runner = ConversationRunner(
            prospect_callback=_scripted("yes please"),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "booked"
        # Runner reconciled the missing state_update.
        assert result.final_state.booked is True

    def test_escalate_event_forces_escalated_true_even_if_agent_forgot(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(text="Hi."),
                envelope_factory(
                    text="Let me get someone.",
                    events=[{"type": "escalate", "reason": "discount request"}],
                    state_updates={},
                ),
            ]
        )

        runner = ConversationRunner(
            prospect_callback=_scripted("Can I get 20% off?"),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert result.termination_reason == "escalated"
        assert result.final_state.escalated is True


class TestNoCrossCallMemory:
    def test_two_consecutive_runs_share_no_state(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        """Origin R12 / AE5: every call starts with empty state."""
        # Two booking sequences (3 envelopes each).
        for _ in range(2):
            mock_anthropic_client.queue_envelopes(
                [
                    envelope_factory(text="Hi."),
                    envelope_factory(
                        text="OK", state_updates={"discovery": {"subject": "reading"}}
                    ),
                    envelope_factory(
                        text="Booking",
                        state_updates={"booked": True},
                        events=[{"type": "book_trial"}],
                    ),
                ]
            )

        def make_runner() -> ConversationRunner:
            return ConversationRunner(
                prospect_callback=_scripted("hi", "yes please"),
                system_prompt=SYSTEM_PROMPT,
                client=mock_anthropic_client,
            )

        run1 = make_runner().run()
        run2 = make_runner().run()

        assert run1.final_state.discovery.subject == "reading"
        assert run2.final_state.discovery.subject == "reading"
        # The two CallResult objects are distinct, and neither result references
        # the other's state object — there is no shared mutable state.
        assert run1.final_state is not run2.final_state
        assert run1.transcript is not run2.transcript


class TestAuditLogIntegrity:
    def test_every_audit_log_entry_is_a_valid_event(
        self, mock_anthropic_client, envelope_factory
    ) -> None:
        from sales_agent.contracts.events import (
            BookTrial,
            DiscoveryQuestionAsked,
            ObjectionSurfaced,
        )

        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(
                    text="Hi.",
                    events=[
                        {"type": "discovery_question_asked", "field": "subject"}
                    ],
                ),
                envelope_factory(
                    text="OK",
                    events=[
                        {"type": "objection_surfaced", "objection_summary": "anxious"}
                    ],
                ),
                envelope_factory(
                    text="Booking",
                    events=[{"type": "book_trial"}],
                ),
            ]
        )

        runner = ConversationRunner(
            prospect_callback=_scripted("a", "b"),
            system_prompt=SYSTEM_PROMPT,
            client=mock_anthropic_client,
        )

        result = runner.run()

        assert isinstance(result.audit_log[0], DiscoveryQuestionAsked)
        assert isinstance(result.audit_log[1], ObjectionSurfaced)
        assert isinstance(result.audit_log[2], BookTrial)


class TestConstructorValidation:
    def test_max_turns_below_one_raises(self, mock_anthropic_client) -> None:
        with pytest.raises(ValueError):
            ConversationRunner(
                prospect_callback=_scripted(),
                system_prompt=SYSTEM_PROMPT,
                client=mock_anthropic_client,
                max_turns=0,
            )


class TestTerminalReasonHelper:
    def test_no_terminal_events_returns_none(self) -> None:
        from sales_agent.contracts.events import DiscoveryQuestionAsked

        events = [DiscoveryQuestionAsked(type="discovery_question_asked", field="subject")]
        assert _terminal_reason_from_events(events) is None

    def test_book_trial_returns_booked(self) -> None:
        from sales_agent.contracts.events import BookTrial

        assert _terminal_reason_from_events([BookTrial(type="book_trial")]) == "booked"

    def test_escalate_returns_escalated(self) -> None:
        from sales_agent.contracts.events import Escalate

        events = [Escalate(type="escalate", reason="discount")]
        assert _terminal_reason_from_events(events) == "escalated"


def test_default_max_turns_is_forty() -> None:
    assert DEFAULT_MAX_TURNS == 40
