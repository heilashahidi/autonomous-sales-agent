"""Tests for AgentState, StateUpdates, and merge_state deep-merge semantics."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sales_agent.contracts.state import (
    AgentState,
    DiscoveryFields,
    DiscoveryUpdate,
    StateUpdates,
    merge_state,
)


class TestAgentStateDefaults:
    def test_default_state_is_empty(self) -> None:
        state = AgentState()
        assert state.discovery == DiscoveryFields()
        assert state.objection_surfaced is False
        assert state.true_need_reframed is False
        assert state.booked is False
        assert state.escalated is False

    def test_discovery_defaults_to_all_none(self) -> None:
        d = DiscoveryFields()
        assert d.subject is None
        assert d.grade is None
        assert d.urgency is None
        assert d.budget_hint is None
        assert d.schedule is None


class TestAgentStateClosed:
    def test_extra_top_level_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AgentState.model_validate({"random_field": "no"})

    def test_extra_discovery_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AgentState.model_validate(
                {"discovery": {"subject": "math", "grade_level": "7"}}
            )


class TestStateUpdatesClosed:
    def test_extra_top_level_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            StateUpdates.model_validate({"bogus": True})

    def test_extra_discovery_field_rejected(self) -> None:
        # The schema must reject near-synonyms like "grade_level" so the agent
        # cannot silently corrupt harness scoring (ADV-1 finding).
        with pytest.raises(ValidationError):
            StateUpdates.model_validate({"discovery": {"grade_level": "7"}})

    def test_partial_update_allowed(self) -> None:
        u = StateUpdates.model_validate({"discovery": {"subject": "math"}})
        assert u.discovery is not None
        assert u.discovery.subject == "math"
        assert u.discovery.grade is None


class TestMergeState:
    def test_subject_then_grade_preserves_both(self) -> None:
        """Origin AE1: 'Subject and grade-level state fields remain populated from prior turns.'"""
        turn1 = StateUpdates.model_validate({"discovery": {"subject": "math"}})
        turn2 = StateUpdates.model_validate({"discovery": {"grade": "7"}})

        state = AgentState()
        state = merge_state(state, turn1)
        state = merge_state(state, turn2)

        assert state.discovery.subject == "math"
        assert state.discovery.grade == "7"

    def test_boolean_flag_update(self) -> None:
        state = AgentState()
        updates = StateUpdates.model_validate({"objection_surfaced": True})

        new_state = merge_state(state, updates)

        assert new_state.objection_surfaced is True
        assert new_state.true_need_reframed is False

    def test_returns_new_instance(self) -> None:
        state = AgentState()
        new_state = merge_state(state, StateUpdates(booked=True))

        assert new_state is not state
        assert state.booked is False
        assert new_state.booked is True

    def test_empty_updates_returns_equivalent_state(self) -> None:
        state = AgentState(
            objection_surfaced=True,
            discovery=DiscoveryFields(subject="math", grade="7"),
        )

        new_state = merge_state(state, StateUpdates())

        assert new_state.discovery.subject == "math"
        assert new_state.discovery.grade == "7"
        assert new_state.objection_surfaced is True

    def test_overwrite_existing_discovery_field(self) -> None:
        state = AgentState(discovery=DiscoveryFields(subject="math"))
        updates = StateUpdates(discovery=DiscoveryUpdate(subject="reading"))

        new_state = merge_state(state, updates)

        assert new_state.discovery.subject == "reading"

    def test_multi_turn_full_discovery(self) -> None:
        """Five turns each capture one discovery field; final state has all five."""
        state = AgentState()
        for field, value in [
            ("subject", "math"),
            ("grade", "7"),
            ("urgency", "this_month"),
            ("budget_hint", "affordable_preferred"),
            ("schedule", "weekday_evenings"),
        ]:
            state = merge_state(
                state, StateUpdates(discovery=DiscoveryUpdate(**{field: value}))
            )

        assert state.discovery.subject == "math"
        assert state.discovery.grade == "7"
        assert state.discovery.urgency == "this_month"
        assert state.discovery.budget_hint == "affordable_preferred"
        assert state.discovery.schedule == "weekday_evenings"
