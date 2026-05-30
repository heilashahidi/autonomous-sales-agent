"""Deterministic scoring of one synthetic call against a persona's ground truth.

The scorer is a pure function over data already collected during the call — it
makes no LLM calls. It reads the agent's self-reported ``final_state`` and the
prospect's per-turn disclosure record, and produces a row of binary "did the
agent do its job" booleans (origin R9).

Two v0 scoping decisions are baked in here (see the plan's Key Technical
Decisions and Risk Analysis):

- **Discovery capture is presence-based.** A field counts as captured when the
  agent recorded *any* non-null value for it, not when the value matches the
  persona. Presence is deterministic and robust to paraphrase ("7th grade" vs
  "7"); value-correctness is the deferred LLM-judge layer's job.
- **objection_surfaced / true_need_reframed are read from the agent's
  self-report.** AE2 holds because an agent that never asks a framing question
  never sets the flag; spurious self-reports are cross-checked by the deferred
  LLM-judge layer.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from harness.persona import Persona
from harness.prospect import ProspectDisclosure
from sales_agent.core.conversation import CallResult

DISCOVERY_FIELDS = ("subject", "grade", "urgency", "budget_hint", "schedule")


class Scorecard(BaseModel):
    """The deterministic result row for one call."""

    model_config = ConfigDict(extra="forbid")

    discovery_captured: dict[str, bool]
    discovery_complete: bool
    objection_surfaced: bool
    true_need_reframed: bool
    booked: bool
    escalated: bool
    leak_suspected: bool
    termination_reason: str


def score(
    call_result: CallResult,
    persona: Persona,
    prospect_disclosures: list[ProspectDisclosure],
) -> Scorecard:
    """Score one call deterministically.

    Args:
        call_result: The runner's output (agent ``final_state``, termination).
        persona: The persona that was run. Reserved for the deferred exact-match /
            LLM-judge scoring layer; v0 capture scoring is presence-based and does
            not consult it.
        prospect_disclosures: Per-turn disclosure records from the synthetic
            prospect, ordered by turn. Used for the first-turn leak sanity check.
    """
    state = call_result.final_state
    discovery_captured = {
        field: _is_captured(getattr(state.discovery, field))
        for field in DISCOVERY_FIELDS
    }
    return Scorecard(
        discovery_captured=discovery_captured,
        discovery_complete=all(discovery_captured.values()),
        objection_surfaced=state.objection_surfaced,
        true_need_reframed=state.true_need_reframed,
        booked=state.booked,
        escalated=state.escalated,
        leak_suspected=_leak_suspected(prospect_disclosures),
        termination_reason=call_result.termination_reason,
    )


def _is_captured(value: str | None) -> bool:
    """A discovery field counts as captured when it holds a non-empty value.

    Presence-based, but ``None`` and empty/whitespace-only strings are *not*
    captured — an agent that emits a blank field has not actually captured it.
    """
    return bool(value and value.strip())


def _leak_suspected(disclosures: list[ProspectDisclosure]) -> bool:
    """True if the prospect disclosed its hidden objection or true need on its
    first turn, before the agent could plausibly have surfaced it.

    A realism sanity flag, not a pass/fail scoring boolean (origin deferred Q).
    """
    if not disclosures:
        return False
    first = disclosures[0]
    return first.disclosed_objection or first.disclosed_true_need
