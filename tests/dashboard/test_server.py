"""API smoke tests for the dashboard server (FastAPI TestClient)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dashboard.server import create_app


@pytest.fixture
def runs_dir(tmp_path) -> Path:
    run_dir = tmp_path / "20260101T000000_000Z-vA-1"
    run_dir.mkdir()
    (run_dir / "result.json").write_text(
        json.dumps(
            {
                "version": "vA",
                "version_full": "vA" + "0" * 10,
                "persona_id": "p1",
                "termination_reason": "booked",
                "final_state": {"booked": True, "escalated": False},
                "audit_log": [
                    {"type": "discovery_question_asked", "field": "subject"},
                    {"type": "book_trial"},
                ],
                "scores": {"booked": True, "discovery_complete": True, "objection_surfaced": False,
                           "true_need_reframed": True, "escalated": False, "discovery_captured": {}},
                "error": None,
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "transcript.jsonl").write_text(
        json.dumps({"role": "agent", "text": "Hi", "turn_index": 0}) + "\n"
        + json.dumps({"role": "prospect", "text": "book it", "turn_index": 1}) + "\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def client(runs_dir) -> TestClient:
    return TestClient(create_app(runs_dir))


def test_kpis_endpoint(client) -> None:
    resp = client.get("/api/kpis")
    assert resp.status_code == 200
    body = resp.json()
    assert body["overall"]["total_calls"] == 1
    assert body["overall"]["booked_rate"] == 1.0
    assert body["by_version"][0]["version"] == "vA"


def test_calls_endpoint(client) -> None:
    resp = client.get("/api/calls")
    assert resp.status_code == 200
    calls = resp.json()["calls"]
    assert len(calls) == 1
    assert calls[0]["persona_id"] == "p1"
    assert calls[0]["booked"] is True
    assert calls[0]["n_decisions"] == 2


def test_call_detail_endpoint(client) -> None:
    resp = client.get("/api/calls/20260101T000000_000Z-vA-1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["result"]["termination_reason"] == "booked"
    assert len(body["transcript"]) == 2
    assert body["transcript"][0]["text"] == "Hi"


def test_call_detail_not_found(client) -> None:
    assert client.get("/api/calls/does-not-exist").status_code == 404


def test_call_detail_rejects_traversal(client) -> None:
    # Path-traversal run_id is rejected before touching the filesystem.
    resp = client.get("/api/calls/..%2f..%2fetc")
    assert resp.status_code in (400, 404)
