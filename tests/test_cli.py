"""Tests for the CLI: argument parsing, scripted-prospect run, artifact writing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sales_agent.cli import main


def _write_script(path: Path, script: list[str]) -> None:
    path.write_text(json.dumps(script), encoding="utf-8")


class TestVersionCommand:
    def test_version_prints_hash_and_exits_zero(self, capsys, monkeypatch) -> None:
        # Force a clean argv.
        exit_code = main(["version"])
        captured = capsys.readouterr()
        assert exit_code == 0
        # Output is a 12-char hex string followed by newline.
        assert len(captured.out.strip()) == 12


class TestRunCommandHappyPath:
    def test_booking_run_writes_artifacts(
        self, tmp_path, mock_anthropic_client, envelope_factory
    ) -> None:
        # Three-envelope booking sequence.
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(text="Hi, I'm Alex."),
                envelope_factory(
                    text="Got it, math.",
                    state_updates={"discovery": {"subject": "math"}},
                ),
                envelope_factory(
                    text="Booking your trial.",
                    state_updates={"booked": True},
                    events=[{"type": "book_trial"}],
                ),
            ]
        )

        script_path = tmp_path / "prospect.json"
        _write_script(script_path, ["I need math help.", "Yes, book it."])
        output_dir = tmp_path / "runs"

        exit_code = main(
            [
                "run",
                "--prospect-script",
                str(script_path),
                "--output-dir",
                str(output_dir),
            ],
            client_factory=lambda _api_key: mock_anthropic_client,
        )

        assert exit_code == 0

        # Exactly one timestamped run dir was created.
        run_dirs = list(output_dir.iterdir())
        assert len(run_dirs) == 1
        run_dir = run_dirs[0]
        assert (run_dir / "transcript.jsonl").exists()
        assert (run_dir / "result.json").exists()
        assert (run_dir / "version.txt").exists()

    def test_result_json_has_expected_shape(
        self, tmp_path, mock_anthropic_client, envelope_factory
    ) -> None:
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(text="Hi."),
                envelope_factory(
                    text="Booking.",
                    state_updates={"booked": True},
                    events=[{"type": "book_trial"}],
                ),
            ]
        )
        script_path = tmp_path / "p.json"
        _write_script(script_path, ["yes"])
        output_dir = tmp_path / "runs"

        main(
            [
                "run",
                "--prospect-script",
                str(script_path),
                "--output-dir",
                str(output_dir),
            ],
            client_factory=lambda _: mock_anthropic_client,
        )

        run_dir = next(iter(output_dir.iterdir()))
        result: dict[str, Any] = json.loads(
            (run_dir / "result.json").read_text(encoding="utf-8")
        )

        assert set(result.keys()) >= {
            "version",
            "version_full",
            "termination_reason",
            "final_state",
            "audit_log",
            "error",
        }
        assert result["termination_reason"] == "booked"
        assert result["final_state"]["booked"] is True
        assert result["error"] is None
        assert any(event["type"] == "book_trial" for event in result["audit_log"])

    def test_transcript_jsonl_has_one_turn_per_line(
        self, tmp_path, mock_anthropic_client, envelope_factory
    ) -> None:
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(text="Hi, I'm Alex."),
                envelope_factory(
                    text="Booking.",
                    state_updates={"booked": True},
                    events=[{"type": "book_trial"}],
                ),
            ]
        )
        script_path = tmp_path / "p.json"
        _write_script(script_path, ["yes"])
        output_dir = tmp_path / "runs"

        main(
            ["run", "--prospect-script", str(script_path), "--output-dir", str(output_dir)],
            client_factory=lambda _: mock_anthropic_client,
        )

        run_dir = next(iter(output_dir.iterdir()))
        lines = (run_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()

        # Greeting (agent) + prospect (1) + agent (2) = 3 turns.
        assert len(lines) == 3
        for line in lines:
            turn = json.loads(line)
            assert {"role", "text", "turn_index"} <= turn.keys()


class TestRunCommandEscalatedPath:
    def test_escalated_termination_recorded_in_result_json(
        self, tmp_path, mock_anthropic_client, envelope_factory
    ) -> None:
        """R6: CLI artifact tests must cover escalated termination."""
        mock_anthropic_client.queue_envelopes(
            [
                envelope_factory(text="Hi."),
                envelope_factory(
                    text="Let me get someone.",
                    events=[{"type": "escalate", "reason": "discount"}],
                ),
            ]
        )
        script_path = tmp_path / "p.json"
        _write_script(script_path, ["Can I get 20% off?"])
        output_dir = tmp_path / "runs"

        exit_code = main(
            ["run", "--prospect-script", str(script_path), "--output-dir", str(output_dir)],
            client_factory=lambda _: mock_anthropic_client,
        )

        assert exit_code == 0
        run_dir = next(iter(output_dir.iterdir()))
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
        assert result["termination_reason"] == "escalated"
        assert result["final_state"]["escalated"] is True


class TestRunCommandProspectEndedPath:
    def test_prospect_ended_termination_recorded_in_result_json(
        self, tmp_path, mock_anthropic_client, envelope_factory
    ) -> None:
        """R6: CLI artifact tests must cover prospect_ended termination."""
        mock_anthropic_client.queue_envelope(envelope_factory(text="Hi."))
        script_path = tmp_path / "p.json"
        _write_script(script_path, [])  # empty script → prospect_callback returns None immediately
        output_dir = tmp_path / "runs"

        exit_code = main(
            ["run", "--prospect-script", str(script_path), "--output-dir", str(output_dir)],
            client_factory=lambda _: mock_anthropic_client,
        )

        assert exit_code == 0
        run_dir = next(iter(output_dir.iterdir()))
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
        assert result["termination_reason"] == "prospect_ended"


class TestRunDirCollision:
    def test_two_runs_in_quick_succession_do_not_collide(
        self, tmp_path, mock_anthropic_client, envelope_factory
    ) -> None:
        """Cross-persona finding: harness invocations in the same UTC second must
        not crash on FileExistsError after burning LLM tokens."""
        for _ in range(2):
            mock_anthropic_client.queue_envelopes(
                [
                    envelope_factory(text="Hi."),
                    envelope_factory(
                        text="Booking.",
                        events=[{"type": "book_trial"}],
                    ),
                ]
            )

        script_path = tmp_path / "p.json"
        _write_script(script_path, ["yes"])
        output_dir = tmp_path / "runs"

        exit_code_1 = main(
            ["run", "--prospect-script", str(script_path), "--output-dir", str(output_dir)],
            client_factory=lambda _: mock_anthropic_client,
        )
        exit_code_2 = main(
            ["run", "--prospect-script", str(script_path), "--output-dir", str(output_dir)],
            client_factory=lambda _: mock_anthropic_client,
        )

        assert exit_code_1 == 0
        assert exit_code_2 == 0
        # Both runs produced distinct directories.
        run_dirs = list(output_dir.iterdir())
        assert len(run_dirs) == 2


class TestRunCommandAgentErrorPath:
    def test_run_exits_nonzero_on_agent_error(
        self, tmp_path, mock_anthropic_client
    ) -> None:
        # All retries fail on the greeting → agent_error.
        for _ in range(10):
            mock_anthropic_client.queue_envelope({"events": [], "state_updates": {}})

        script_path = tmp_path / "p.json"
        _write_script(script_path, [])
        output_dir = tmp_path / "runs"

        exit_code = main(
            ["run", "--prospect-script", str(script_path), "--output-dir", str(output_dir)],
            client_factory=lambda _: mock_anthropic_client,
        )

        assert exit_code == 3

        run_dir = next(iter(output_dir.iterdir()))
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
        assert result["termination_reason"] == "agent_error"
        assert result["error"] is not None


class TestRunCommandMaxTurns:
    def test_max_turns_terminates_cleanly(
        self, tmp_path, mock_anthropic_client, envelope_factory
    ) -> None:
        for _ in range(10):
            mock_anthropic_client.queue_envelope(envelope_factory(text="ok"))

        script_path = tmp_path / "p.json"
        _write_script(script_path, ["a", "b", "c", "d", "e"])
        output_dir = tmp_path / "runs"

        exit_code = main(
            [
                "run",
                "--prospect-script",
                str(script_path),
                "--output-dir",
                str(output_dir),
                "--max-turns",
                "3",
            ],
            client_factory=lambda _: mock_anthropic_client,
        )

        assert exit_code == 0  # max_turns is a clean termination, not an error.
        run_dir = next(iter(output_dir.iterdir()))
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
        assert result["termination_reason"] == "max_turns"


class TestPromptScriptValidation:
    def test_missing_script_file_raises(self, tmp_path, mock_anthropic_client) -> None:
        with pytest.raises(FileNotFoundError):
            main(
                [
                    "run",
                    "--prospect-script",
                    str(tmp_path / "does-not-exist.json"),
                    "--output-dir",
                    str(tmp_path / "runs"),
                ],
                client_factory=lambda _: mock_anthropic_client,
            )

    def test_non_list_script_raises(self, tmp_path, mock_anthropic_client) -> None:
        script_path = tmp_path / "bad.json"
        script_path.write_text('{"not": "a list"}', encoding="utf-8")

        with pytest.raises(ValueError):
            main(
                [
                    "run",
                    "--prospect-script",
                    str(script_path),
                    "--output-dir",
                    str(tmp_path / "runs"),
                ],
                client_factory=lambda _: mock_anthropic_client,
            )

    def test_non_string_elements_raise(self, tmp_path, mock_anthropic_client) -> None:
        script_path = tmp_path / "bad.json"
        script_path.write_text('["hello", 42]', encoding="utf-8")

        with pytest.raises(ValueError):
            main(
                [
                    "run",
                    "--prospect-script",
                    str(script_path),
                    "--output-dir",
                    str(tmp_path / "runs"),
                ],
                client_factory=lambda _: mock_anthropic_client,
            )
