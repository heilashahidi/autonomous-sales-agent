"""Tests for the dashboard's pure aggregation layer."""

from __future__ import annotations

import json
from pathlib import Path

from dashboard.aggregate import compute_kpis, load_calls


def _write_run(
    runs_dir: Path,
    run_id: str,
    payload: dict,
    *,
    transcript: list[dict] | None = None,
) -> None:
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "result.json").write_text(json.dumps(payload), encoding="utf-8")
    if transcript is not None:
        (run_dir / "transcript.jsonl").write_text(
            "\n".join(json.dumps(t) for t in transcript), encoding="utf-8"
        )


def _harness_payload(version: str, *, booked: bool, discovery_complete: bool) -> dict:
    return {
        "version": version,
        "version_full": version + "0" * 52,
        "persona_id": "price_pushy_algebra",
        "termination_reason": "booked" if booked else "escalated",
        "final_state": {"booked": booked, "escalated": not booked},
        "audit_log": [{"type": "book_trial"}] if booked else [{"type": "escalate", "reason": "x"}],
        "scores": {
            "discovery_captured": {
                "subject": True, "grade": True, "urgency": discovery_complete,
                "budget_hint": discovery_complete, "schedule": discovery_complete,
            },
            "discovery_complete": discovery_complete,
            "objection_surfaced": True,
            "true_need_reframed": booked,
            "booked": booked,
            "escalated": not booked,
            "termination_reason": "booked" if booked else "escalated",
        },
        "error": None,
    }


class TestLoadCalls:
    def test_empty_dir_returns_empty(self, tmp_path) -> None:
        assert load_calls(tmp_path) == []

    def test_missing_dir_returns_empty(self, tmp_path) -> None:
        assert load_calls(tmp_path / "nope") == []

    def test_parses_and_sorts_newest_first(self, tmp_path) -> None:
        _write_run(tmp_path, "20260101T000000_000Z-aaa-1", _harness_payload("aaa", booked=True, discovery_complete=True))
        _write_run(tmp_path, "20260601T000000_000Z-bbb-2", _harness_payload("bbb", booked=False, discovery_complete=False))
        calls = load_calls(tmp_path)
        assert [c.run_id[:8] for c in calls] == ["20260601", "20260101"]

    def test_corrupt_file_skipped(self, tmp_path) -> None:
        _write_run(tmp_path, "20260101T000000_000Z-aaa-1", _harness_payload("aaa", booked=True, discovery_complete=True))
        bad = tmp_path / "20260101T000000_000Z-bad-2"
        bad.mkdir()
        (bad / "result.json").write_text("{not json", encoding="utf-8")
        calls = load_calls(tmp_path)
        assert len(calls) == 1

    def test_unscored_call_resolves_from_final_state(self, tmp_path) -> None:
        payload = {
            "version": "cli1",
            "version_full": "cli1" + "0" * 8,
            "lead_id": "lead-9",
            "prior_call_count": 2,
            "termination_reason": "booked",
            "final_state": {
                "discovery": {"subject": "math", "grade": "8", "urgency": None, "budget_hint": None, "schedule": None},
                "objection_surfaced": False,
                "true_need_reframed": True,
                "booked": True,
                "escalated": False,
            },
            "audit_log": [{"type": "book_trial"}],
            "error": None,
        }
        _write_run(tmp_path, "20260101T000000_000Z-cli1-1", payload)
        call = load_calls(tmp_path)[0]
        assert call.scored is False
        assert call.booked is True
        assert call.discovery_captured_count == 2
        assert call.discovery_complete is False
        assert call.true_need_reframed is True
        assert call.is_returning_lead is True
        assert call.prior_call_count == 2


class TestComputeKpis:
    def test_rates_and_version_grouping(self, tmp_path) -> None:
        # Version A: 2 booked / 2 → 100% booked. Version B: 0 booked / 2 → 0%.
        _write_run(tmp_path, "20260101T000000_000Z-vA-1", _harness_payload("vA", booked=True, discovery_complete=True))
        _write_run(tmp_path, "20260101T000001_000Z-vA-2", _harness_payload("vA", booked=True, discovery_complete=False))
        _write_run(tmp_path, "20260101T000002_000Z-vB-1", _harness_payload("vB", booked=False, discovery_complete=True))
        _write_run(tmp_path, "20260101T000003_000Z-vB-2", _harness_payload("vB", booked=False, discovery_complete=False))

        kpis = compute_kpis(load_calls(tmp_path))
        overall = kpis["overall"]
        assert overall["total_calls"] == 4
        assert overall["booked"] == 2
        assert overall["booked_rate"] == 0.5
        assert overall["discovery_complete"] == 2
        assert overall["termination_breakdown"]["booked"] == 2
        assert overall["termination_breakdown"]["escalated"] == 2

        by_version = {v["version"]: v for v in kpis["by_version"]}
        assert by_version["vA"]["booked_rate"] == 1.0
        assert by_version["vB"]["booked_rate"] == 0.0
        assert by_version["vA"]["total_calls"] == 2

    def test_empty_dataset_safe(self, tmp_path) -> None:
        kpis = compute_kpis(load_calls(tmp_path))
        assert kpis["overall"]["total_calls"] == 0
        assert kpis["overall"]["booked_rate"] == 0.0
        assert kpis["by_version"] == []
