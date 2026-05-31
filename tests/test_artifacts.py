"""Regression tests for the shared artifact writer (U5a).

IRON RULE: extracting ``sales_agent.artifacts`` out of ``cli`` and ``harness``
must not change the on-disk bytes. These tests pin the ``result.json`` key
ORDER (load-bearing — the harness reads it), the JSON formatting (indent /
ensure_ascii / trailing newline), the ``version.txt`` bytes, and the run-dir
name shape, for BOTH the base (CLI/voice) and persona+scores (harness) shapes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sales_agent.artifacts import (
    build_result_payload,
    make_run_dir,
    write_artifacts,
)
from sales_agent.contracts.envelope import Envelope
from sales_agent.contracts.state import AgentState
from sales_agent.core.conversation import CallResult
from sales_agent.core.turn import Turn


@pytest.fixture
def booked_call_result() -> CallResult:
    """A terminal 'booked' call with a greeting + agent turn and one event."""
    envelope = Envelope.model_validate(
        {
            "text": "Booked!",
            "events": [{"type": "book_trial"}],
            "state_updates": {"booked": True},
        }
    )
    state = AgentState(booked=True)
    transcript = [
        Turn(role="agent", text="Hi there!", turn_index=0),
        Turn(role="prospect", text="Yes, book it.", turn_index=1),
        Turn(role="agent", text="Booked!", turn_index=2),
    ]
    return CallResult(
        final_state=state,
        transcript=transcript,
        audit_log=list(envelope.events),
        termination_reason="booked",
        error=None,
    )


class TestPayloadKeyOrder:
    """The harness depends on result.json key order; pin it for both shapes."""

    def test_base_shape_exact_key_order(self, booked_call_result) -> None:
        payload = build_result_payload(
            booked_call_result, version="abc123", version_full="abc123" + "0" * 58
        )
        assert list(payload.keys()) == [
            "version",
            "version_full",
            "termination_reason",
            "final_state",
            "audit_log",
            "error",
        ]
        # persona_id / scores are absent in the base shape, not present-but-null.
        assert "persona_id" not in payload
        assert "scores" not in payload

    def test_harness_shape_exact_key_order(self, booked_call_result) -> None:
        payload = build_result_payload(
            booked_call_result,
            version="abc123",
            version_full="abc123" + "0" * 58,
            persona_id="p1",
            scores={"booked": True, "discovery_complete": False},
        )
        # persona_id after version_full; scores after audit_log; error last.
        assert list(payload.keys()) == [
            "version",
            "version_full",
            "persona_id",
            "termination_reason",
            "final_state",
            "audit_log",
            "scores",
            "error",
        ]


class TestMakeRunDir:
    def test_base_name_shape_no_tag(self, tmp_path) -> None:
        run_dir = make_run_dir(tmp_path, "ver12char345")
        # {ts}-{version}-{suffix}: version present, no extra tag segment.
        assert run_dir.parent == tmp_path
        assert "ver12char345" in run_dir.name
        assert run_dir.is_dir()

    def test_tagged_name_includes_tag(self, tmp_path) -> None:
        run_dir = make_run_dir(tmp_path, "ver12char345", tag="persona7")
        assert "ver12char345" in run_dir.name
        assert "persona7" in run_dir.name

    def test_two_calls_same_second_do_not_collide(self, tmp_path) -> None:
        a = make_run_dir(tmp_path, "v", tag="p")
        b = make_run_dir(tmp_path, "v", tag="p")
        assert a != b
        assert a.exists() and b.exists()


class TestWriteArtifactsBytes:
    def test_writes_three_files(self, tmp_path, booked_call_result) -> None:
        run_dir = make_run_dir(tmp_path, "v12")
        payload = build_result_payload(
            booked_call_result, version="v12", version_full="v12full"
        )
        write_artifacts(
            run_dir,
            booked_call_result.transcript,
            payload,
            version="v12",
            version_full="v12full",
        )
        assert (run_dir / "transcript.jsonl").exists()
        assert (run_dir / "result.json").exists()
        assert (run_dir / "version.txt").exists()

    def test_result_json_formatting_is_pinned(
        self, tmp_path, booked_call_result
    ) -> None:
        """indent=2, ensure_ascii=False, trailing newline, key order preserved on disk."""
        run_dir = make_run_dir(tmp_path, "v12")
        payload = build_result_payload(
            booked_call_result,
            version="v12",
            version_full="v12full",
            persona_id="p1",
            scores={"booked": True},
        )
        write_artifacts(
            run_dir,
            booked_call_result.transcript,
            payload,
            version="v12",
            version_full="v12full",
        )
        text = (run_dir / "result.json").read_text(encoding="utf-8")
        # Exact formatting pin: catches any drift in indent/ensure_ascii/newline.
        assert text == json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        # Key order survives the round-trip to disk.
        on_disk = json.loads(text)
        assert list(on_disk.keys()) == [
            "version",
            "version_full",
            "persona_id",
            "termination_reason",
            "final_state",
            "audit_log",
            "scores",
            "error",
        ]

    def test_non_ascii_text_not_escaped(self, tmp_path) -> None:
        """ensure_ascii=False: a turn with non-ASCII must round-trip as literal UTF-8."""
        result = CallResult(
            final_state=AgentState(),
            transcript=[Turn(role="agent", text="¡Hola! café", turn_index=0)],
            audit_log=[],
            termination_reason="max_turns",
            error=None,
        )
        run_dir = make_run_dir(tmp_path, "v")
        write_artifacts(
            run_dir,
            result.transcript,
            build_result_payload(result, version="v", version_full="vf"),
            version="v",
            version_full="vf",
        )
        line = (run_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()[0]
        assert "café" in line  # not \u-escaped

    def test_version_txt_exact_bytes(self, tmp_path, booked_call_result) -> None:
        run_dir = make_run_dir(tmp_path, "shortver")
        write_artifacts(
            run_dir,
            booked_call_result.transcript,
            build_result_payload(
                booked_call_result, version="shortver", version_full="thelongversion"
            ),
            version="shortver",
            version_full="thelongversion",
        )
        assert (run_dir / "version.txt").read_text(encoding="utf-8") == (
            "shortver\nthelongversion\n"
        )

    def test_transcript_one_turn_per_line_in_order(
        self, tmp_path, booked_call_result
    ) -> None:
        run_dir = make_run_dir(tmp_path, "v")
        write_artifacts(
            run_dir,
            booked_call_result.transcript,
            build_result_payload(booked_call_result, version="v", version_full="vf"),
            version="v",
            version_full="vf",
        )
        lines = (run_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(lines) == 3
        parsed = [json.loads(line) for line in lines]
        assert [t["turn_index"] for t in parsed] == [0, 1, 2]
        for turn in parsed:
            assert {"role", "text", "turn_index"} <= turn.keys()
