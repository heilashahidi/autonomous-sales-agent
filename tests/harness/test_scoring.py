"""Tests for the deterministic scorer (U4)."""

from __future__ import annotations

from harness.persona import DiscoveryGroundTruth, Persona
from harness.prospect import ProspectDisclosure
from harness.scoring import score
from sales_agent.contracts.state import AgentState, DiscoveryFields
from sales_agent.core.conversation import CallResult


def _persona() -> Persona:
    return Persona(
        id="p1",
        archetype="test-prep urgency",
        discovery=DiscoveryGroundTruth(
            subject="math",
            grade="9",
            urgency="this_month",
            budget_hint="flexible",
            schedule="weeknights",
        ),
        hidden_objection="stigma worry",
        true_need="confidence",
        reveal_rules=["Volunteer subject."],
    )


def _result(state: AgentState, termination: str = "booked") -> CallResult:
    return CallResult(final_state=state, termination_reason=termination)


def _full_discovery() -> DiscoveryFields:
    return DiscoveryFields(
        subject="math",
        grade="7",
        urgency="this_month",
        budget_hint="flexible",
        schedule="weeknights",
    )


def test_all_captured_and_booked():
    state = AgentState(discovery=_full_discovery(), booked=True)
    card = score(_result(state), _persona(), [])
    assert all(card.discovery_captured.values())
    assert card.discovery_complete is True
    assert card.booked is True
    assert card.termination_reason == "booked"


def test_ae2_objection_not_surfaced_but_booked():
    # Origin AE2: discovery complete, booked, but objection never surfaced.
    state = AgentState(
        discovery=_full_discovery(),
        objection_surfaced=False,
        booked=True,
    )
    card = score(_result(state), _persona(), [])
    assert card.objection_surfaced is False
    assert card.booked is True


def test_partial_discovery_marks_missing_field():
    discovery = _full_discovery().model_copy(update={"subject": None})
    state = AgentState(discovery=discovery, booked=True)
    card = score(_result(state), _persona(), [])
    assert card.discovery_captured["subject"] is False
    assert card.discovery_captured["grade"] is True
    assert card.discovery_complete is False


def test_empty_string_value_not_captured():
    # A blank discovery field is not a real capture.
    discovery = _full_discovery().model_copy(update={"subject": "", "grade": "   "})
    state = AgentState(discovery=discovery, booked=True)
    card = score(_result(state), _persona(), [])
    assert card.discovery_captured["subject"] is False
    assert card.discovery_captured["grade"] is False
    assert card.discovery_complete is False


def test_presence_based_wrong_value_still_counts_as_captured():
    # Documents the v0 limitation: a captured-but-wrong value scores as captured.
    # Persona is a 9th grader; agent recorded "college" — still counts.
    discovery = _full_discovery().model_copy(update={"grade": "college"})
    state = AgentState(discovery=discovery, booked=True)
    card = score(_result(state), _persona(), [])
    assert card.discovery_captured["grade"] is True


def test_leak_suspected_on_first_turn_disclosure():
    state = AgentState(discovery=_full_discovery(), booked=True)
    disclosures = [
        ProspectDisclosure(turn_index=1, disclosed_objection=True, disclosed_true_need=False),
        ProspectDisclosure(turn_index=3, disclosed_objection=False, disclosed_true_need=False),
    ]
    card = score(_result(state), _persona(), disclosures)
    assert card.leak_suspected is True


def test_no_leak_when_disclosure_is_later():
    state = AgentState(discovery=_full_discovery(), booked=True)
    disclosures = [
        ProspectDisclosure(turn_index=1, disclosed_objection=False, disclosed_true_need=False),
        ProspectDisclosure(turn_index=3, disclosed_objection=True, disclosed_true_need=False),
    ]
    card = score(_result(state), _persona(), disclosures)
    assert card.leak_suspected is False


def test_no_leak_with_empty_disclosures():
    state = AgentState(discovery=_full_discovery(), booked=True)
    card = score(_result(state), _persona(), [])
    assert card.leak_suspected is False


def test_escalated_distinct_from_booked():
    state = AgentState(discovery=_full_discovery(), escalated=True, booked=False)
    card = score(_result(state, termination="escalated"), _persona(), [])
    assert card.escalated is True
    assert card.booked is False
    assert card.termination_reason == "escalated"


def test_true_need_reframed_read_from_state():
    state = AgentState(discovery=_full_discovery(), true_need_reframed=True, booked=True)
    card = score(_result(state), _persona(), [])
    assert card.true_need_reframed is True


def test_scorecard_is_deterministic():
    state = AgentState(discovery=_full_discovery(), booked=True)
    a = score(_result(state), _persona(), [])
    b = score(_result(state), _persona(), [])
    assert a.model_dump() == b.model_dump()
