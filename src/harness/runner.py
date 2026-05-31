"""Orchestrate one synthetic call: persona -> prospect -> agent runner -> score -> artifacts.

Wires the harness pieces around the agent's shipped ``ConversationRunner``. The
agent is driven through its real system prompt (``assemble_system_prompt``) so a
synthetic call exercises exactly the behavior a real call would. Artifacts mirror
the agent CLI's shape (``sales_agent.cli``) — a timestamped, non-overwriting run
directory holding ``transcript.jsonl``, ``result.json``, and ``version.txt`` —
with ``persona_id`` and the deterministic ``scores`` block added to
``result.json``.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness.persona import Persona
from harness.prospect import ProspectModel, build_prospect_callback
from harness.scoring import Scorecard, score
from sales_agent.core.conversation import (
    DEFAULT_MAX_TURNS,
    CallResult,
    ConversationRunner,
)
from sales_agent.core.turn import EnvelopeModel
from sales_agent.prompts.loader import assemble_system_prompt
from sales_agent.versioning import compute_agent_version


@dataclass
class RunOutcome:
    """Result of one orchestrated synthetic call."""

    run_dir: Path
    call_result: CallResult
    scorecard: Scorecard
    version: str
    version_full: str
    persona_id: str


def run_synthetic_call(
    persona: Persona,
    output_dir: Path,
    *,
    agent_model: EnvelopeModel,
    prospect_model: ProspectModel,
    max_turns: int | None = None,
) -> RunOutcome:
    """Run one synthetic call and write its artifacts.

    Args:
        persona: The persona to play.
        output_dir: Directory under which a timestamped run dir is created.
        agent_model: Structured-output runnable driving the sales agent (system
            under test), bound to ``Envelope``.
        prospect_model: Structured-output runnable driving the synthetic prospect,
            bound to ``ProspectReply``. May share a chat model with ``agent_model``.
        max_turns: Explicit cap; overrides the persona's ``max_turns``, which in
            turn overrides the agent default.
    """
    # Compute the version once so the run dir name and result.json cannot disagree
    # even if the prompt/KB files are edited mid-run (mirrors sales_agent.cli).
    version_full = compute_agent_version(full=True)
    version = version_full[:12]

    prospect = build_prospect_callback(persona, prospect_model)
    effective_max_turns = _resolve_max_turns(max_turns, persona)

    runner = ConversationRunner(
        prospect_callback=prospect,
        system_prompt=assemble_system_prompt(),
        model=agent_model,
        max_turns=effective_max_turns,
    )
    call_result = runner.run()
    scorecard = score(call_result, persona, prospect.disclosures)

    run_dir = _make_run_dir(output_dir, version, persona.id)
    _write_artifacts(
        run_dir,
        call_result,
        scorecard,
        persona_id=persona.id,
        version=version,
        version_full=version_full,
    )
    return RunOutcome(
        run_dir=run_dir,
        call_result=call_result,
        scorecard=scorecard,
        version=version,
        version_full=version_full,
        persona_id=persona.id,
    )


def _resolve_max_turns(explicit: int | None, persona: Persona) -> int:
    if explicit is not None:
        return explicit
    if persona.max_turns is not None:
        return persona.max_turns
    return DEFAULT_MAX_TURNS


def _make_run_dir(output_dir: Path, version: str, persona_id: str) -> Path:
    """Create a run directory tagged with both the agent version and persona ID.

    Name shape: ``{ts_ms}-{version}-{persona_id}-{suffix}``. The millisecond
    timestamp plus a random suffix guarantee distinct directories across runs
    (origin R11) — including two runs of the same persona at the same version.
    The version segment guarantees two different agent versions land in
    different directories (origin R10, AE3).
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    timestamp = now.strftime("%Y%m%dT%H%M%S") + f"_{now.microsecond // 1000:03d}Z"
    suffix = secrets.token_hex(3)
    run_dir = output_dir / f"{timestamp}-{version}-{persona_id}-{suffix}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def _write_artifacts(
    run_dir: Path,
    result: CallResult,
    scorecard: Scorecard,
    *,
    persona_id: str,
    version: str,
    version_full: str,
) -> None:
    """Write transcript.jsonl, result.json (+ persona_id + scores), and version.txt."""
    transcript_path = run_dir / "transcript.jsonl"
    with transcript_path.open("w", encoding="utf-8") as fh:
        for turn in result.transcript:
            fh.write(turn.model_dump_json() + "\n")

    result_payload: dict[str, Any] = {
        "version": version,
        "version_full": version_full,
        "persona_id": persona_id,
        "termination_reason": result.termination_reason,
        "final_state": result.final_state.model_dump(),
        "audit_log": [event.model_dump() for event in result.audit_log],
        "scores": scorecard.model_dump(),
        "error": result.error,
    }
    (run_dir / "result.json").write_text(
        json.dumps(result_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    (run_dir / "version.txt").write_text(
        f"{version}\n{version_full}\n", encoding="utf-8"
    )
