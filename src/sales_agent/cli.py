"""Command-line entry point. The synthetic-prospect harness imports this seam.

Subcommands:

- ``sales-agent run --prospect-script <path> --output-dir <path> [--max-turns N]``
  Runs one synthetic call against the scripted prospect and writes
  ``transcript.jsonl``, ``result.json``, and ``version.txt`` to a timestamped
  subdirectory of ``--output-dir``.

- ``sales-agent version``
  Prints the current agent version hash (12-char SHA256 prefix).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from sales_agent.core.conversation import (
    CallResult,
    ConversationRunner,
    DEFAULT_MAX_TURNS,
)
from sales_agent.core.turn import EnvelopeModel, Turn
from sales_agent.contracts.envelope import Envelope
from sales_agent.prompts.loader import assemble_system_prompt
from sales_agent.providers.chat import build_structured_model
from sales_agent.versioning import compute_agent_version

logger = logging.getLogger(__name__)


# A factory that builds the agent's structured-output model from parsed args.
# Injectable so tests can supply a fake runnable instead of a live provider.
ModelFactory = Callable[[argparse.Namespace], EnvelopeModel]


def main(
    argv: list[str] | None = None,
    *,
    model_factory: ModelFactory | None = None,
) -> int:
    """CLI entry point. Returns process exit code.

    ``model_factory`` lets tests inject a fake structured-output runnable without
    a live provider. Production callers should not pass it — the default factory
    builds a LangChain model via ``build_structured_model``.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        print(compute_agent_version())
        return 0

    if args.command == "run":
        return _cmd_run(args, model_factory=model_factory or _default_model_factory)

    parser.print_help()
    return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sales-agent",
        description="Nerdy K-12 autonomous sales agent v0",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser(
        "run", help="Run one synthetic call against a scripted prospect"
    )
    run_parser.add_argument(
        "--prospect-script",
        required=True,
        type=Path,
        help="Path to a JSON file containing a list of prospect utterances",
    )
    run_parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="Directory under which a timestamped run directory will be created",
    )
    run_parser.add_argument(
        "--max-turns",
        type=int,
        default=DEFAULT_MAX_TURNS,
        help=f"Maximum total turns before forced termination (default {DEFAULT_MAX_TURNS})",
    )
    run_parser.add_argument(
        "--provider",
        default=None,
        help="LLM provider: openai (default) or anthropic. Falls back to SALES_AGENT_PROVIDER env var.",
    )
    run_parser.add_argument(
        "--model",
        default=None,
        help="Model name override (defaults to the provider's default).",
    )
    run_parser.add_argument(
        "--api-key",
        default=None,
        help="Provider API key. Defaults to the provider's conventional env var.",
    )

    sub.add_parser("version", help="Print the current agent version hash and exit")

    return parser


def _cmd_run(args: argparse.Namespace, *, model_factory: ModelFactory) -> int:
    script = _load_prospect_script(args.prospect_script)
    model = model_factory(args)

    # Compute the version once at the start of the run so the directory name
    # and the result.json version field cannot disagree, even if prompt or KB
    # files are edited mid-run.
    version_full = compute_agent_version(full=True)
    version = version_full[:12]

    runner = ConversationRunner(
        prospect_callback=_make_scripted_callback(script),
        system_prompt=assemble_system_prompt(),
        model=model,
        max_turns=args.max_turns,
    )

    result = runner.run()
    run_dir = _make_run_dir(args.output_dir, version)
    _write_artifacts(run_dir, result, version=version, version_full=version_full)

    print(f"Run wrote to: {run_dir}")
    print(f"  termination_reason: {result.termination_reason}")
    if result.error:
        print(f"  error: {result.error}")
    return 0 if result.termination_reason != "agent_error" else 3


def _default_model_factory(args: argparse.Namespace) -> EnvelopeModel:
    """Build the agent's structured-output model from CLI args (live provider)."""
    return build_structured_model(
        Envelope,
        provider=args.provider,
        model=args.model,
        api_key=args.api_key,
    )


def _load_prospect_script(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"Prospect script not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise ValueError(
            f"{path}: expected a JSON list of strings, got {type(raw).__name__}"
        )
    return raw


def _make_scripted_callback(
    script: list[str],
) -> Callable[[list[Turn]], str | None]:
    """Build a callback that walks ``script`` and returns ``None`` past the end.

    When the script runs out, the runner treats this as ``prospect_ended`` —
    indistinguishable from a real hangup. The exhaustion is logged at WARNING so
    the developer can see when a scripted run terminated because the script was
    short, not because the prospect ended naturally.
    """
    index = 0

    def callback(transcript: list[Turn]) -> str | None:
        nonlocal index
        if index >= len(script):
            logger.warning(
                "prospect script exhausted after %d turns; runner will terminate "
                "as prospect_ended (lengthen the script if the agent should "
                "continue the conversation)",
                len(script),
            )
            return None
        text = script[index]
        index += 1
        return text

    return callback


def _make_run_dir(output_dir: Path, version: str) -> Path:
    """Create a run directory under ``output_dir``.

    Timestamp resolution is milliseconds + a 6-char random suffix so concurrent
    harness invocations within the same UTC second don't collide on
    ``FileExistsError`` after burning LLM tokens.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    timestamp = now.strftime("%Y%m%dT%H%M%S") + f"_{now.microsecond // 1000:03d}Z"
    suffix = secrets.token_hex(3)
    run_dir = output_dir / f"{timestamp}-{version}-{suffix}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def _write_artifacts(
    run_dir: Path,
    result: CallResult,
    *,
    version: str,
    version_full: str,
) -> None:
    """Write transcript.jsonl, result.json, and version.txt."""
    transcript_path = run_dir / "transcript.jsonl"
    with transcript_path.open("w", encoding="utf-8") as fh:
        for turn in result.transcript:
            fh.write(turn.model_dump_json() + "\n")

    result_payload: dict[str, Any] = {
        "version": version,
        "version_full": version_full,
        "termination_reason": result.termination_reason,
        "final_state": result.final_state.model_dump(),
        "audit_log": [event.model_dump() for event in result.audit_log],
        "error": result.error,
    }
    (run_dir / "result.json").write_text(
        json.dumps(result_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    (run_dir / "version.txt").write_text(
        f"{version}\n{version_full}\n", encoding="utf-8"
    )


if __name__ == "__main__":
    sys.exit(main())
