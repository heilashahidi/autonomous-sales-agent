"""Cross-call memory: persist what the agent learned about a lead, reload it next call.

This is the PRD Minimum Requirement *"remembers conversation history across calls,
carrying over any existing conversation history"* and *"handle leads with full prior
info, partial info, or none."* A call is keyed by an opaque ``lead_id``; on call end
the agent's cumulative discovery + framing state and a window of transcript turns are
written to a per-lead JSON file, and a later call for the same lead is **seeded** from
that file.

Two carry-over effects, both observable:

1. **Skip-when-known.** ``seed_state_from_record`` rebuilds an ``AgentState`` with the
   prior call's discovery fields populated. The agent's existing skip-when-already-known
   behavior is driven off ``state.discovery``, so a returning lead is *not* re-asked for
   facts it already gave — no new prompt logic required.
2. **Conversational continuity.** ``prior_turns`` are replayed into the turn prompt as a
   separate ``<prior_call_history>`` block (see ``core.turn``), so the agent can reference
   the earlier conversation ("when we spoke last time...").

What is **not** carried over: ``booked`` / ``escalated``. Those are per-call terminal
outcomes — a new call starts fresh on them even for a known lead.

Storage is a flat directory of ``{slug}.json`` files (one per lead), default
``runs/memory/``. This mirrors the file-per-call artifact convention and needs no
database for the demo; the LangChain memory / shared store swap is a documented TODO.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from sales_agent.contracts.state import AgentState, DiscoveryFields
from sales_agent.core.conversation import CallResult
from sales_agent.core.turn import Turn

logger = logging.getLogger(__name__)

DEFAULT_MEMORY_DIR = Path("runs/memory")

# Cap the carried-over transcript so a chatty returning lead can't grow the prompt
# unbounded across many calls. The most recent turns matter most for continuity.
DEFAULT_PRIOR_TURNS_WINDOW = 12

_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")


class PriorTurn(BaseModel):
    """One carried-over transcript turn (role + text only — indices are per-call)."""

    model_config = ConfigDict(extra="forbid")

    role: str
    text: str


class MemoryRecord(BaseModel):
    """Everything remembered about one lead across calls."""

    model_config = ConfigDict(extra="forbid")

    lead_id: str
    call_count: int = 0
    discovery: DiscoveryFields = Field(default_factory=DiscoveryFields)
    objection_surfaced: bool = False
    true_need_reframed: bool = False
    prior_turns: list[PriorTurn] = Field(default_factory=list)
    last_termination_reason: str | None = None


class MemoryStore(Protocol):
    """Load/save a lead's :class:`MemoryRecord`."""

    def load(self, lead_id: str) -> MemoryRecord | None: ...

    def save(self, record: MemoryRecord) -> None: ...


def _slug(lead_id: str) -> str:
    """Filesystem-safe stem for a lead id. Rejects empty/separator-only ids."""
    slug = _SLUG_RE.sub("_", lead_id.strip()).strip("_")
    if not slug:
        raise ValueError(f"lead_id {lead_id!r} has no filesystem-safe characters")
    return slug


class FileMemoryStore:
    """``MemoryStore`` backed by one JSON file per lead under ``base_dir``."""

    def __init__(self, base_dir: Path = DEFAULT_MEMORY_DIR) -> None:
        self.base_dir = Path(base_dir)

    def _path(self, lead_id: str) -> Path:
        return self.base_dir / f"{_slug(lead_id)}.json"

    def load(self, lead_id: str) -> MemoryRecord | None:
        path = self._path(lead_id)
        if not path.exists():
            return None
        try:
            return MemoryRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - a corrupt memory file must not crash a call
            logger.warning("ignoring unreadable memory file: %s", path, exc_info=True)
            return None

    def save(self, record: MemoryRecord) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        path = self._path(record.lead_id)
        path.write_text(
            json.dumps(record.model_dump(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )


def seed_state_from_record(record: MemoryRecord) -> AgentState:
    """Build the starting :class:`AgentState` for a returning lead.

    Discovery fields and the two framing flags carry over; ``booked``/``escalated``
    reset to ``False`` because they are per-call terminal outcomes.
    """
    return AgentState(
        discovery=record.discovery.model_copy(),
        objection_surfaced=record.objection_surfaced,
        true_need_reframed=record.true_need_reframed,
        booked=False,
        escalated=False,
    )


def prior_turns_as_turns(record: MemoryRecord) -> list[Turn]:
    """Render the carried-over turns as :class:`Turn` objects for the prompt block.

    Indices are re-numbered from 0 — they label position within the *prior* call only
    and never collide with the current call's transcript (rendered separately).
    """
    kept = [pt for pt in record.prior_turns if pt.role in ("agent", "prospect")]
    return [
        Turn(role=pt.role, text=pt.text, turn_index=i)  # type: ignore[arg-type]
        for i, pt in enumerate(kept)
    ]


def record_after_call(
    prior: MemoryRecord | None,
    lead_id: str,
    result: CallResult,
    *,
    prior_turns_window: int = DEFAULT_PRIOR_TURNS_WINDOW,
) -> MemoryRecord:
    """Fold one finished call into the lead's memory and return the updated record.

    Discovery merges field-by-field (a new non-null value wins; an unanswered field
    keeps its prior value), the framing flags latch ``True`` once set, the transcript
    is appended and capped to the most recent ``prior_turns_window`` turns, and the
    call count increments.
    """
    base = prior or MemoryRecord(lead_id=lead_id)
    merged_discovery = _merge_discovery(base.discovery, result.final_state.discovery)

    turns = list(base.prior_turns)
    turns.extend(
        PriorTurn(role=t.role, text=t.text) for t in result.transcript
    )
    if len(turns) > prior_turns_window:
        turns = turns[-prior_turns_window:]

    return MemoryRecord(
        lead_id=lead_id,
        call_count=base.call_count + 1,
        discovery=merged_discovery,
        objection_surfaced=base.objection_surfaced or result.final_state.objection_surfaced,
        true_need_reframed=base.true_need_reframed or result.final_state.true_need_reframed,
        prior_turns=turns,
        last_termination_reason=result.termination_reason,
    )


def _merge_discovery(
    prior: DiscoveryFields, latest: DiscoveryFields
) -> DiscoveryFields:
    """Latest non-null field value wins; otherwise keep the prior value."""
    merged = prior.model_dump()
    for field, value in latest.model_dump().items():
        if value is not None and str(value).strip():
            merged[field] = value
    return DiscoveryFields.model_validate(merged)
