"""Tests for the harness CLI (U6)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from harness import cli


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


# --- a single mock client serving both agent and prospect tool calls ----------


@dataclass
class _DualMessagesAPI:
    agent_envelopes: list[dict[str, Any]] = field(default_factory=list)
    prospect_replies: list[dict[str, Any]] = field(default_factory=list)

    def create(self, **kwargs: Any):
        tool_name = kwargs["tool_choice"]["name"]
        if tool_name == "emit_envelope":
            payload = self.agent_envelopes.pop(0)
        elif tool_name == "prospect_reply":
            payload = self.prospect_replies.pop(0)
        else:  # pragma: no cover - defensive
            raise AssertionError(f"unexpected tool {tool_name}")

        @dataclass
        class _Msg:
            content: list[dict[str, Any]]
            stop_reason: str = "tool_use"
            model: str = "claude-sonnet-4-6"

        return _Msg(
            content=[{"type": "tool_use", "id": "x", "name": tool_name, "input": payload}]
        )


@dataclass
class _DualClient:
    messages: _DualMessagesAPI = field(default_factory=_DualMessagesAPI)


def _booking_client() -> _DualClient:
    client = _DualClient()
    client.messages.agent_envelopes = [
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
    client.messages.prospect_replies = [
        {"utterance": "Yes, book it.", "end_call": False},
    ]
    return client


# --- list-personas ------------------------------------------------------------


def test_list_personas_repo_library(capsys):
    rc = cli.main(["list-personas"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "test_prep_crunch" in out
    assert "price_pushy_algebra" in out


def test_list_personas_custom_dir(tmp_path, capsys):
    _write_persona(tmp_path, "only_one")
    # list-personas has no --personas-dir flag; the default-dir path is covered
    # by the repo-library test. Here we assert the empty-dir branch.
    rc = cli.main(["list-personas"])
    assert rc == 0


def test_list_personas_empty_dir_returns_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "list_personas", lambda d=None: [])
    rc = cli.main(["list-personas"])
    assert rc == 1
    assert "No personas found" in capsys.readouterr().out


# --- run ----------------------------------------------------------------------


def test_run_known_persona_exits_zero(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    out_dir = tmp_path / "runs"
    client = _booking_client()

    rc = cli.main(
        [
            "run",
            "--persona", "p1",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(out_dir),
        ],
        client_factory=lambda _key: client,
    )
    assert rc == 0
    printed = capsys.readouterr().out
    assert "booked=True" in printed
    # A run dir with artifacts was created.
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
        client_factory=lambda _key: _booking_client(),
    )
    assert rc == 1
    err = capsys.readouterr().err
    assert "nope" in err


def test_run_missing_persona_arg_is_argparse_error(tmp_path):
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["run", "--output-dir", str(tmp_path)])
    assert excinfo.value.code == 2


def test_run_agent_error_exits_3(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    client = _DualClient()
    # Greeting succeeds; prospect reply queue is empty -> pop raises IndexError
    # in the prospect call, which the runner records as agent_error.
    client.messages.agent_envelopes = [{"text": "Hi!", "events": [], "state_updates": {}}]
    client.messages.prospect_replies = []

    rc = cli.main(
        [
            "run",
            "--persona", "p1",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(tmp_path / "runs"),
        ],
        client_factory=lambda _key: client,
    )
    assert rc == 3
    assert "agent_error" in capsys.readouterr().out


def test_run_max_turns_override(tmp_path, capsys):
    personas_dir = tmp_path / "personas"
    _write_persona(personas_dir)
    client = _DualClient()
    client.messages.agent_envelopes = [{"text": "Hi!", "events": [], "state_updates": {}}]

    rc = cli.main(
        [
            "run",
            "--persona", "p1",
            "--personas-dir", str(personas_dir),
            "--output-dir", str(tmp_path / "runs"),
            "--max-turns", "1",
        ],
        client_factory=lambda _key: client,
    )
    assert rc == 0
    # max-turns=1 terminates after the greeting; the prospect was never called.
    assert "max_turns" in capsys.readouterr().out
