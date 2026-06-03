"""Shared run-artifact writer for the agent CLI, the harness, and (soon) voice.

Three callers produce the same on-disk shape for one call; this module is the
single source of truth so they cannot drift (DRY; closes TODOS P3). Extracted
from ``sales_agent.cli`` and ``harness.runner``, which previously held
near-identical copies.

Artifact layout (one timestamped, non-overwriting directory per call)::

    {ts_ms}-{version}[-{tag}]-{suffix}/
      ├── transcript.jsonl   one Turn JSON per line, in order
      ├── result.json        see shape below
      └── version.txt         "{version}\n{version_full}\n"

``result.json`` key order is LOAD-BEARING — the harness reads it and the U5a
regression tests pin it byte-for-byte. ``persona_id`` and ``scores`` are
inserted only when supplied, at fixed positions, so every caller's output is
byte-identical to the pre-extraction code::

    base (CLI / voice):                with persona + scores (harness):
      version                            version
      version_full                       version_full
                                         persona_id          ← inserted
      termination_reason                 termination_reason
      final_state                        final_state
      audit_log                          audit_log
                                         scores              ← inserted
      error                              error

The ``tag`` segment in the directory name is ``persona_id`` for the harness and
absent for the CLI/voice (which have no persona). Millisecond timestamp + random
suffix guarantee distinct dirs across concurrent runs within one UTC second
(origin R11); the version segment guarantees two agent versions never collide
(origin R10 / AE3).
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from sales_agent.core.conversation import CallResult
from sales_agent.core.turn import Turn


def make_run_dir(output_dir: Path, version: str, *, tag: str | None = None) -> Path:
    """Create a fresh, non-overwriting run directory under ``output_dir``.

    Name shape: ``{ts_ms}-{version}-{suffix}`` or, when ``tag`` is given,
    ``{ts_ms}-{version}-{tag}-{suffix}``. The millisecond timestamp plus a 6-char
    random suffix make collisions within the same UTC second effectively
    impossible, so concurrent runs never crash on ``FileExistsError`` after
    burning LLM tokens.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    timestamp = now.strftime("%Y%m%dT%H%M%S") + f"_{now.microsecond // 1000:03d}Z"
    suffix = secrets.token_hex(3)
    stem = f"{timestamp}-{version}-{suffix}" if tag is None else f"{timestamp}-{version}-{tag}-{suffix}"
    run_dir = output_dir / stem
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def build_result_payload(
    result: CallResult,
    *,
    version: str,
    version_full: str,
    persona_id: str | None = None,
    scores: Mapping[str, Any] | None = None,
    lead_id: str | None = None,
    prior_call_count: int | None = None,
) -> dict[str, Any]:
    """Build the ``result.json`` payload with the canonical, fixed key order.

    ``persona_id`` (harness) is inserted after ``version_full``; ``scores``
    (harness) after ``audit_log``. ``lead_id`` / ``prior_call_count`` (cross-call
    memory) are inserted after ``persona_id`` when supplied — they let the dashboard
    flag returning-lead calls. Every optional field is omitted when ``None``, so the
    CLI / voice / harness paths that pass nothing get their exact prior bytes (the
    U5a byte-for-byte regression tests rely on this).
    """
    payload: dict[str, Any] = {
        "version": version,
        "version_full": version_full,
    }
    if persona_id is not None:
        payload["persona_id"] = persona_id
    if lead_id is not None:
        payload["lead_id"] = lead_id
    if prior_call_count is not None:
        payload["prior_call_count"] = prior_call_count
    payload["termination_reason"] = result.termination_reason
    payload["final_state"] = result.final_state.model_dump()
    payload["audit_log"] = [event.model_dump() for event in result.audit_log]
    if scores is not None:
        payload["scores"] = dict(scores)
    payload["error"] = result.error
    return payload


def write_artifacts(
    run_dir: Path,
    transcript: Iterable[Turn],
    result_payload: Mapping[str, Any],
    *,
    version: str,
    version_full: str,
    transcript_rows: list[Mapping[str, Any]] | None = None,
) -> None:
    """Write ``transcript.jsonl``, ``result.json``, and ``version.txt``.

    ``result_payload`` is written verbatim (build it with
    :func:`build_result_payload`), so callers control the exact key order. JSON
    formatting (``indent=2``, ``ensure_ascii=False``, trailing newline) is fixed
    here so every caller's bytes match.

    ``transcript_rows`` is an optional override: when provided, those dicts are
    written one-per-line instead of serializing ``transcript`` directly. The voice
    path uses it to attach ``spoken_text`` to agent rows. CLI/harness pass ``None``
    and get the unchanged ``Turn.model_dump_json()`` output (byte-identical).
    """
    transcript_path = run_dir / "transcript.jsonl"
    with transcript_path.open("w", encoding="utf-8") as fh:
        if transcript_rows is not None:
            for row in transcript_rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        else:
            for turn in transcript:
                fh.write(turn.model_dump_json() + "\n")

    (run_dir / "result.json").write_text(
        json.dumps(result_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    (run_dir / "version.txt").write_text(
        f"{version}\n{version_full}\n", encoding="utf-8"
    )
