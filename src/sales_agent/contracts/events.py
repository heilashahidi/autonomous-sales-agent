"""Closed-set discriminated union for agent-emitted events."""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DiscoveryQuestionAsked(_StrictModel):
    """The agent asked a discovery question this turn."""

    type: Literal["discovery_question_asked"]
    field: str


class ObjectionSurfaced(_StrictModel):
    """The agent surfaced an objection raised by the prospect this turn."""

    type: Literal["objection_surfaced"]
    objection_summary: str


class TrueNeedReframed(_StrictModel):
    """The agent reframed the conversation toward the true need beneath the stated request."""

    type: Literal["true_need_reframed"]
    reframe_summary: str


class PivotToClose(_StrictModel):
    """The agent pivoted toward the close (offering to book a trial)."""

    type: Literal["pivot_to_close"]


class BookTrial(_StrictModel):
    """The agent booked a trial session — terminal event."""

    type: Literal["book_trial"]


class Escalate(_StrictModel):
    """The agent escalated to a human teammate — terminal event. Reason is required."""

    type: Literal["escalate"]
    reason: str


Event = Annotated[
    Union[
        DiscoveryQuestionAsked,
        ObjectionSurfaced,
        TrueNeedReframed,
        PivotToClose,
        BookTrial,
        Escalate,
    ],
    Field(discriminator="type"),
]


EVENT_TYPE_NAMES: frozenset[str] = frozenset(
    {
        "discovery_question_asked",
        "objection_surfaced",
        "true_need_reframed",
        "pivot_to_close",
        "book_trial",
        "escalate",
    }
)
