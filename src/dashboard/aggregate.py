"""Pure aggregation of run artifacts into sales KPIs. No I/O beyond reading files.

A "call" is one ``result.json`` under the runs directory (written identically by the
harness, the CLI, and the live voice server — see ``sales_agent.artifacts``). This
module turns a directory of those into:

- per-call rows (:class:`CallRecord`) with the KPI booleans resolved, and
- per-agent-version rollups (:func:`compute_kpis`) — booked rate, escalation rate,
  discovery completeness, objection-surfaced rate, true-need-reframe rate, the
  termination-reason breakdown, and how many calls were returning leads.

KPI resolution prefers the harness's deterministic ``scores`` block when present
(that is the scored, ground-truth-aware view); for un-scored CLI/voice calls it
falls back to the agent's self-reported ``final_state``. Both are recorded so the
dashboard can show which calls were scored.

Everything here is a pure function over parsed JSON, so it unit-tests against tiny
fixture directories with no server and no LLM.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DISCOVERY_FIELDS = ("subject", "grade", "urgency", "budget_hint", "schedule")

# Termination reasons we always show a column for, even at zero, so the breakdown
# is stable across datasets (mirrors core.conversation.TerminationReason).
TERMINATION_REASONS = (
    "booked",
    "escalated",
    "prospect_ended",
    "max_turns",
    "agent_error",
)


@dataclass
class CallRecord:
    """One call's artifacts with KPI booleans resolved."""

    run_id: str
    version: str
    persona_id: str | None
    lead_id: str | None
    prior_call_count: int | None
    termination_reason: str
    error: str | None
    scored: bool
    booked: bool
    escalated: bool
    discovery_complete: bool
    discovery_captured_count: int
    objection_surfaced: bool
    true_need_reframed: bool
    decisions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_returning_lead(self) -> bool:
        return bool(self.prior_call_count)

    def summary(self) -> dict[str, Any]:
        """The compact row the dashboard's calls table renders."""
        return {
            "run_id": self.run_id,
            "version": self.version,
            "persona_id": self.persona_id,
            "lead_id": self.lead_id,
            "prior_call_count": self.prior_call_count,
            "is_returning_lead": self.is_returning_lead,
            "termination_reason": self.termination_reason,
            "scored": self.scored,
            "booked": self.booked,
            "escalated": self.escalated,
            "discovery_complete": self.discovery_complete,
            "discovery_captured_count": self.discovery_captured_count,
            "objection_surfaced": self.objection_surfaced,
            "true_need_reframed": self.true_need_reframed,
            "n_decisions": len(self.decisions),
            "error": self.error,
        }


def load_calls(runs_dir: Path) -> list[CallRecord]:
    """Parse every ``*/result.json`` under ``runs_dir`` into a :class:`CallRecord`.

    Unreadable or malformed files are skipped with a warning rather than failing the
    whole dashboard. Results are sorted by ``run_id`` (timestamp-prefixed, so this is
    chronological) descending — newest first.
    """
    runs_dir = Path(runs_dir)
    records: list[CallRecord] = []
    if not runs_dir.is_dir():
        return records
    for result_path in sorted(runs_dir.glob("*/result.json")):
        try:
            raw = json.loads(result_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - one bad file must not blank the dashboard
            logger.warning("skipping unreadable result.json: %s", result_path, exc_info=True)
            continue
        records.append(_record_from_result(result_path.parent.name, raw))
    records.sort(key=lambda r: r.run_id, reverse=True)
    return records


def _record_from_result(run_id: str, raw: dict[str, Any]) -> CallRecord:
    final_state = raw.get("final_state") or {}
    discovery = final_state.get("discovery") or {}
    scores = raw.get("scores")
    scored = isinstance(scores, dict)

    if scored:
        booked = bool(scores.get("booked"))
        escalated = bool(scores.get("escalated"))
        discovery_complete = bool(scores.get("discovery_complete"))
        objection = bool(scores.get("objection_surfaced"))
        reframed = bool(scores.get("true_need_reframed"))
        captured = scores.get("discovery_captured") or {}
        captured_count = sum(1 for f in DISCOVERY_FIELDS if captured.get(f))
    else:
        booked = bool(final_state.get("booked"))
        escalated = bool(final_state.get("escalated"))
        captured_count = sum(1 for f in DISCOVERY_FIELDS if _present(discovery.get(f)))
        discovery_complete = captured_count == len(DISCOVERY_FIELDS)
        objection = bool(final_state.get("objection_surfaced"))
        reframed = bool(final_state.get("true_need_reframed"))

    return CallRecord(
        run_id=run_id,
        version=str(raw.get("version", "unknown")),
        persona_id=raw.get("persona_id"),
        lead_id=raw.get("lead_id"),
        prior_call_count=raw.get("prior_call_count"),
        termination_reason=str(raw.get("termination_reason", "unknown")),
        error=raw.get("error"),
        scored=scored,
        booked=booked,
        escalated=escalated,
        discovery_complete=discovery_complete,
        discovery_captured_count=captured_count,
        objection_surfaced=objection,
        true_need_reframed=reframed,
        decisions=list(raw.get("audit_log") or []),
    )


def _present(value: Any) -> bool:
    return bool(value and str(value).strip())


def _rate(numerator: int, denominator: int) -> float:
    """Rounded fraction in [0, 1]; 0.0 when there are no calls (avoid div-by-zero)."""
    return round(numerator / denominator, 4) if denominator else 0.0


def _kpi_block(calls: list[CallRecord]) -> dict[str, Any]:
    """Compute the KPI rollup for a set of calls (whole dataset or one version)."""
    n = len(calls)
    booked = sum(c.booked for c in calls)
    escalated = sum(c.escalated for c in calls)
    discovery_complete = sum(c.discovery_complete for c in calls)
    objection = sum(c.objection_surfaced for c in calls)
    reframed = sum(c.true_need_reframed for c in calls)
    termination = {reason: 0 for reason in TERMINATION_REASONS}
    for c in calls:
        termination[c.termination_reason] = termination.get(c.termination_reason, 0) + 1
    return {
        "total_calls": n,
        "booked": booked,
        "booked_rate": _rate(booked, n),
        "escalated": escalated,
        "escalated_rate": _rate(escalated, n),
        "discovery_complete": discovery_complete,
        "discovery_complete_rate": _rate(discovery_complete, n),
        "objection_surfaced_rate": _rate(objection, n),
        "true_need_reframed_rate": _rate(reframed, n),
        "returning_lead_calls": sum(c.is_returning_lead for c in calls),
        "scored_calls": sum(c.scored for c in calls),
        "termination_breakdown": termination,
    }


def compute_kpis(calls: list[CallRecord]) -> dict[str, Any]:
    """Roll calls up into an overall KPI block plus a per-agent-version breakdown.

    Versions are sorted by call count descending so the most-exercised agent leads —
    the typical recursive-improvement comparison (baseline vs variant) reads top-down.
    """
    by_version_map: dict[str, list[CallRecord]] = {}
    for c in calls:
        by_version_map.setdefault(c.version, []).append(c)

    by_version = [
        {"version": version, **_kpi_block(version_calls)}
        for version, version_calls in by_version_map.items()
    ]
    by_version.sort(key=lambda v: v["total_calls"], reverse=True)

    return {
        "overall": _kpi_block(calls),
        "by_version": by_version,
    }
