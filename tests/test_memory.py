"""Tests for cross-call memory: store round-trip, seeding, merge, CLI integration."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sales_agent.cli import main
from sales_agent.contracts.state import AgentState, DiscoveryFields
from sales_agent.core.conversation import CallResult
from sales_agent.core.turn import Turn
from sales_agent.memory import (
    FileMemoryStore,
    MemoryRecord,
    PriorTurn,
    prior_turns_as_turns,
    record_after_call,
    seed_state_from_record,
)


def _write_script(path: Path, script: list[str]) -> None:
    path.write_text(json.dumps(script), encoding="utf-8")


class TestFileMemoryStore:
    def test_round_trip(self, tmp_path) -> None:
        store = FileMemoryStore(tmp_path)
        record = MemoryRecord(
            lead_id="lead-42",
            call_count=2,
            discovery=DiscoveryFields(subject="math", grade="8"),
            objection_surfaced=True,
            prior_turns=[PriorTurn(role="agent", text="Hi"), PriorTurn(role="prospect", text="hello")],
            last_termination_reason="booked",
        )
        store.save(record)
        loaded = store.load("lead-42")
        assert loaded == record

    def test_missing_lead_returns_none(self, tmp_path) -> None:
        assert FileMemoryStore(tmp_path).load("nobody") is None

    def test_corrupt_file_is_ignored(self, tmp_path) -> None:
        store = FileMemoryStore(tmp_path)
        (tmp_path / "lead-bad.json").write_text("{not json", encoding="utf-8")
        assert store.load("lead-bad") is None

    def test_lead_id_is_slugged_safely(self, tmp_path) -> None:
        store = FileMemoryStore(tmp_path)
        store.save(MemoryRecord(lead_id="../../etc/passwd"))
        # No traversal: the file lands inside base_dir.
        files = list(tmp_path.glob("*.json"))
        assert len(files) == 1
        assert files[0].parent == tmp_path
        # And it reloads under the same id.
        assert store.load("../../etc/passwd") is not None

    def test_empty_lead_id_rejected(self, tmp_path) -> None:
        with pytest.raises(ValueError):
            FileMemoryStore(tmp_path).save(MemoryRecord(lead_id="///"))


class TestSeedStateFromRecord:
    def test_carries_discovery_and_flags_resets_terminal(self) -> None:
        record = MemoryRecord(
            lead_id="L",
            discovery=DiscoveryFields(subject="chemistry", grade="11"),
            objection_surfaced=True,
            true_need_reframed=True,
        )
        state = seed_state_from_record(record)
        assert state.discovery.subject == "chemistry"
        assert state.discovery.grade == "11"
        assert state.objection_surfaced is True
        assert state.true_need_reframed is True
        # Terminal outcomes never carry into a new call.
        assert state.booked is False
        assert state.escalated is False


class TestPriorTurnsAsTurns:
    def test_renumbers_and_filters_unknown_roles(self) -> None:
        record = MemoryRecord(
            lead_id="L",
            prior_turns=[
                PriorTurn(role="agent", text="a"),
                PriorTurn(role="system", text="ignored"),
                PriorTurn(role="prospect", text="b"),
            ],
        )
        turns = prior_turns_as_turns(record)
        assert [t.role for t in turns] == ["agent", "prospect"]
        assert [t.turn_index for t in turns] == [0, 1]


class TestRecordAfterCall:
    def _result(self, **state_kwargs) -> CallResult:
        return CallResult(
            final_state=AgentState(**state_kwargs),
            transcript=[
                Turn(role="agent", text="hi", turn_index=0),
                Turn(role="prospect", text="math help", turn_index=1),
            ],
            audit_log=[],
            termination_reason="prospect_ended",
        )

    def test_first_call_creates_record(self) -> None:
        result = self._result(discovery=DiscoveryFields(subject="math"))
        record = record_after_call(None, "lead-1", result)
        assert record.call_count == 1
        assert record.discovery.subject == "math"
        assert len(record.prior_turns) == 2
        assert record.last_termination_reason == "prospect_ended"

    def test_second_call_merges_discovery_new_wins_old_preserved(self) -> None:
        prior = MemoryRecord(
            lead_id="lead-1",
            call_count=1,
            discovery=DiscoveryFields(subject="math", grade="7"),
        )
        # New call captures grade=8 (updated) and urgency (new); subject unspecified.
        result = self._result(
            discovery=DiscoveryFields(grade="8", urgency="this_week")
        )
        record = record_after_call(prior, "lead-1", result)
        assert record.call_count == 2
        assert record.discovery.subject == "math"  # preserved from prior
        assert record.discovery.grade == "8"  # new value wins
        assert record.discovery.urgency == "this_week"  # newly captured

    def test_flags_latch_true(self) -> None:
        prior = MemoryRecord(lead_id="L", objection_surfaced=True)
        result = self._result(objection_surfaced=False, true_need_reframed=True)
        record = record_after_call(prior, "L", result)
        assert record.objection_surfaced is True  # latched from prior
        assert record.true_need_reframed is True  # latched from this call

    def test_transcript_window_caps_growth(self) -> None:
        prior = MemoryRecord(
            lead_id="L",
            prior_turns=[PriorTurn(role="agent", text=f"old{i}") for i in range(20)],
        )
        result = self._result()
        record = record_after_call(prior, "L", result, prior_turns_window=5)
        assert len(record.prior_turns) == 5
        # Most-recent turns are kept (the new call's last turn survives).
        assert record.prior_turns[-1].text == "math help"


class TestCliCrossCallMemory:
    """End-to-end: a second --lead-id run is seeded from the first."""

    def test_returning_lead_state_is_seeded_into_prompt(
        self, tmp_path, agent_model, envelope_factory, monkeypatch
    ) -> None:
        memory_dir = tmp_path / "mem"
        output_dir = tmp_path / "runs"
        script_path = tmp_path / "p.json"
        _write_script(script_path, ["I need help"])

        # ---- Call 1: capture subject=math, then prospect ends. ----
        agent_model.queue_results(
            [
                envelope_factory(text="Hi, what subject?"),
                envelope_factory(
                    text="Math, got it.",
                    state_updates={"discovery": {"subject": "math"}},
                ),
            ]
        )
        main(
            [
                "run",
                "--prospect-script", str(script_path),
                "--output-dir", str(output_dir),
                "--lead-id", "lead-7",
                "--memory-dir", str(memory_dir),
            ],
            model_factory=lambda _args: agent_model,
        )

        # Memory file now exists and remembers subject=math.
        record = FileMemoryStore(memory_dir).load("lead-7")
        assert record is not None
        assert record.call_count == 1
        assert record.discovery.subject == "math"

        # ---- Call 2: same lead. The greeting turn must SEE the carried state. ----
        agent_model.queue_results(
            [
                envelope_factory(text="Welcome back!"),
                envelope_factory(text="Anything else?"),
            ]
        )
        main(
            [
                "run",
                "--prospect-script", str(script_path),
                "--output-dir", str(output_dir),
                "--lead-id", "lead-7",
                "--memory-dir", str(memory_dir),
            ],
            model_factory=lambda _args: agent_model,
        )

        # The prompt for call 2's greeting carried prior subject + history block.
        greeting_messages = agent_model.calls[2]  # call 0,1 were call-1; 2 is call-2 greeting
        user_text = greeting_messages[1].content
        assert "\"subject\": \"math\"" in user_text
        assert "<prior_call_history>" in user_text

        # result.json for call 2 flags the returning lead.
        run_dirs = sorted(output_dir.iterdir())
        result2 = json.loads((run_dirs[-1] / "result.json").read_text(encoding="utf-8"))
        assert result2["lead_id"] == "lead-7"
        assert result2["prior_call_count"] == 1

        # Memory now records two calls.
        assert FileMemoryStore(memory_dir).load("lead-7").call_count == 2
