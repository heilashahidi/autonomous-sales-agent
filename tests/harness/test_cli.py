"""Tests for the harness CLI (U6)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness import cli
from harness.prospect import ProspectReply
from sales_agent.contracts.envelope import Envelope

from tests.conftest import FakeStructuredRunnable


def _write_persona(directory: Path, persona_id: str = "p1") -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{persona_id}.json").write_text(
        json.dumps(
            {
                "id": persona_id,
                "archetype": "test-prep urgency",
                "discovery": {
                    "subject": "math",
                    "grade": "9",
                    "urgency": "this_month",
                    "budget_hint": "flexible",
                    "schedule": "weeknights",
                },
                "hidden_objection": "stigma worry",
                "true_need": "confidence",
                "reveal_rules": ["Volunteer subject."],
            }
        ),
        encoding="utf-8",
    )


def _booking_models() -> tuple[FakeStructuredRunnable, FakeStructuredRunnable]:
    """An (agent_model, prospect_model) pair scripted for a one-turn booking."""
    agent = FakeStructuredRunnable(Envelope)
    agent.queue_results(
        [
            {"text": "Hi!", "events": [], "state_updates": {}},
            {
                "text": "Booked!",
                "events": [{"type": "book_trial"}],
                "state_updates": {
                    "discovery": {
                        "subject": "math",
                        "grade": "9",
                        "urgency": "this_month",
                        "budget_hint": "flexible",
                        "schedule": "weeknights",
                    },
                    "booked": True,
                },
            },
        ]
    )
    prospect = FakeStructuredRunnable(ProspectReply)
    prospect.queue_result({"utterance": "Yes, book it.", "end_call": False})
    return agent, prospect


# --- list-personas ------------------------------------------------------------


def test_list_personas_repo_library(capsys):
    rc = cli.main(["list-personas"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "test_prep_crunch" in out
    assert "price_pushy_algebra" in out


def test_list_personas_empty_dir_returns_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "list_personas", lambda d=None: [])
    rc = cli.main(["list-personas"])
    assert rc == 1
    assert "No personas found" in capsys.readouterr().out


def test_list_personas_corrupt_persona_exits_nonzero(tmp_path, monkeypatch, capsys):
    # A persona that lists but fails to load must surface a nonzero exit.
    monkeypatch.setattr(cli, "list_personas", lambda d=None: ["broken"])

    def _raise(pid, d=None):
        from harness.persona import PersonaError

        raise PersonaError("broken: schema violation")

    monkeypatch.setattr(cli, "load_persona", _raise)
    rc = cli.main(["list-personas"])
    assert rc == 1


# --- run ----------------------------------------------------------------------


def test_run_known_persona_exits_zero(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    out_dir = tmp_path / "runs"
    models = _booking_models()

    rc = cli.main(
        [
            "run",
            "--persona", "p1",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(out_dir),
        ],
        model_factory=lambda _args: models,
    )
    assert rc == 0
    printed = capsys.readouterr().out
    assert "booked=True" in printed
    run_dirs = list(out_dir.iterdir())
    assert len(run_dirs) == 1
    assert (run_dirs[0] / "result.json").exists()


def test_run_unknown_persona_exits_nonzero(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    rc = cli.main(
        [
            "run",
            "--persona", "nope",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(tmp_path / "runs"),
        ],
        model_factory=lambda _args: _booking_models(),
    )
    assert rc == 1
    assert "nope" in capsys.readouterr().err


def test_run_missing_persona_arg_is_argparse_error(tmp_path):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["run", "--output-dir", str(tmp_path)])
    assert excinfo.value.code == 2


def test_run_agent_error_exits_3(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    # Greeting succeeds; the prospect model has nothing queued -> its invoke
    # raises, which the prospect wraps and the runner records as agent_error.
    agent = FakeStructuredRunnable(Envelope)
    agent.queue_result({"text": "Hi!", "events": [], "state_updates": {}})
    prospect = FakeStructuredRunnable(ProspectReply)

    rc = cli.main(
        [
            "run",
            "--persona", "p1",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(tmp_path / "runs"),
        ],
        model_factory=lambda _args: (agent, prospect),
    )
    assert rc == 3
    assert "agent_error" in capsys.readouterr().out


def test_run_nonpositive_max_turns_clean_error(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    rc = cli.main(
        [
            "run",
            "--persona", "p1",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(tmp_path / "runs"),
            "--max-turns", "0",
        ],
        model_factory=lambda _args: _booking_models(),
    )
    assert rc == 1
    assert "max-turns must be >= 1" in capsys.readouterr().err


def test_run_max_turns_override(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    agent = FakeStructuredRunnable(Envelope)
    agent.queue_result({"text": "Hi!", "events": [], "state_updates": {}})
    prospect = FakeStructuredRunnable(ProspectReply)

    rc = cli.main(
        [
            "run",
            "--persona", "p1",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(tmp_path / "runs"),
            "--max-turns", "1",
        ],
        model_factory=lambda _args: (agent, prospect),
    )
    assert rc == 0
    # max-turns=1 terminates after the greeting; the prospect was never called.
    assert "max_turns" in capsys.readouterr().out
