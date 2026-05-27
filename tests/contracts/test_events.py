"""Tests for the closed-set discriminated event union."""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from sales_agent.contracts.events import (
    EVENT_TYPE_NAMES,
    BookTrial,
    DiscoveryQuestionAsked,
    Escalate,
    Event,
    ObjectionSurfaced,
    PivotToClose,
    TrueNeedReframed,
)


_EventAdapter: TypeAdapter[Event] = TypeAdapter(Event)


class TestEventDiscrimination:
    def test_discovery_question_asked_routes_to_correct_model(self) -> None:
        parsed = _EventAdapter.validate_python(
            {"type": "discovery_question_asked", "field": "subject"}
        )
        assert isinstance(parsed, DiscoveryQuestionAsked)
        assert parsed.field == "subject"

    def test_objection_surfaced_requires_summary(self) -> None:
        parsed = _EventAdapter.validate_python(
            {"type": "objection_surfaced", "objection_summary": "prior tutor failed"}
        )
        assert isinstance(parsed, ObjectionSurfaced)

    def test_true_need_reframed_requires_summary(self) -> None:
        parsed = _EventAdapter.validate_python(
            {"type": "true_need_reframed", "reframe_summary": "math anxiety"}
        )
        assert isinstance(parsed, TrueNeedReframed)

    def test_pivot_to_close_has_no_extra_fields(self) -> None:
        parsed = _EventAdapter.validate_python({"type": "pivot_to_close"})
        assert isinstance(parsed, PivotToClose)

    def test_book_trial_has_no_extra_fields(self) -> None:
        parsed = _EventAdapter.validate_python({"type": "book_trial"})
        assert isinstance(parsed, BookTrial)

    def test_escalate_requires_reason(self) -> None:
        parsed = _EventAdapter.validate_python(
            {"type": "escalate", "reason": "discount requested"}
        )
        assert isinstance(parsed, Escalate)


class TestEventRejection:
    def test_unknown_type_rejected(self) -> None:
        with pytest.raises(ValidationError):
            _EventAdapter.validate_python({"type": "unknown_event"})

    def test_missing_required_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            _EventAdapter.validate_python({"type": "discovery_question_asked"})

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            _EventAdapter.validate_python(
                {"type": "book_trial", "extra_key": "should not be here"}
            )

    def test_escalate_without_reason_rejected(self) -> None:
        with pytest.raises(ValidationError):
            _EventAdapter.validate_python({"type": "escalate"})


def test_event_type_names_is_exactly_six() -> None:
    assert len(EVENT_TYPE_NAMES) == 6
