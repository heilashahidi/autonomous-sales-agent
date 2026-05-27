"""Agent-owned state. Closed schema (extra='forbid') — typo-resistant under prompt iteration."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DiscoveryFields(BaseModel):
    """The five required discovery fields the agent must capture before closing."""

    model_config = ConfigDict(extra="forbid")

    subject: str | None = None
    grade: str | None = None
    urgency: str | None = None
    budget_hint: str | None = None
    schedule: str | None = None


class AgentState(BaseModel):
    """Cumulative knowledge about the current call. The agent is the only writer."""

    model_config = ConfigDict(extra="forbid")

    discovery: DiscoveryFields = Field(default_factory=DiscoveryFields)
    objection_surfaced: bool = False
    true_need_reframed: bool = False
    booked: bool = False
    escalated: bool = False


class DiscoveryUpdate(BaseModel):
    """Partial discovery update emitted in an envelope's state_updates."""

    model_config = ConfigDict(extra="forbid")

    subject: str | None = None
    grade: str | None = None
    urgency: str | None = None
    budget_hint: str | None = None
    schedule: str | None = None


class StateUpdates(BaseModel):
    """Partial state delta the agent emits per turn.

    Closed schema (no extra keys) — applied in U4 per the doc-review ADV-1 finding.
    Field-name agreement with AgentState is enforced at the schema layer, so an
    LLM emitting a near-synonym (e.g., ``grade_level`` vs ``grade``) raises a
    ``ValidationError`` instead of silently producing untracked state.
    """

    model_config = ConfigDict(extra="forbid")

    discovery: DiscoveryUpdate | None = None
    objection_surfaced: bool | None = None
    true_need_reframed: bool | None = None
    booked: bool | None = None
    escalated: bool | None = None


def merge_state(current: AgentState, updates: StateUpdates) -> AgentState:
    """Deep-merge ``updates`` into ``current`` and return a new ``AgentState``.

    Semantics:
        - Top-level keys absent from ``updates`` are preserved from ``current``.
        - For ``discovery``, each sub-field present in the update overwrites the
          corresponding field in current.discovery; absent sub-fields are preserved.
        - For scalar fields (objection_surfaced, true_need_reframed, booked,
          escalated), the update value (when not None) overwrites current.

    Origin AE1 requires this: a turn that captures ``subject`` must not erase
    a prior turn's ``grade`` capture.
    """
    current_data: dict[str, Any] = current.model_dump()
    update_data: dict[str, Any] = updates.model_dump(exclude_none=True)
    _deep_merge(current_data, update_data)
    return AgentState.model_validate(current_data)


def _deep_merge(dst: dict[str, Any], src: dict[str, Any]) -> None:
    """In-place deep merge. src wins for scalars; dicts recurse."""
    for key, value in src.items():
        if key in dst and isinstance(dst[key], dict) and isinstance(value, dict):
            _deep_merge(dst[key], value)
        else:
            dst[key] = value
