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
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

from sales_agent.core.conversation import (
    CallResult,
    ConversationRunner,
    DEFAULT_MAX_TURNS,
)
from sales_agent.core.turn import Turn
from sales_agent.prompts.loader import assemble_system_prompt
from sales_agent.versioning import compute_agent_version, compute_agent_version_full

logger = logging.getLogger(__name__)


class _AnthropicClient(Protocol):
    messages: Any


ClientFactory = Callable[[str | None], _AnthropicClient]


def main(
    argv: list[str] | None = None,
    *,
    client_factory: ClientFactory | None = None,
) -> int:
    """CLI entry point. Returns process exit code.

    ``client_factory`` lets tests inject a mock client without monkeypatching
    the anthropic module. Production callers should not pass it — the default
    factory constructs ``anthropic.Anthropic(api_key=...)``.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        print(compute_agent_version())
        return 0

    if args.command == "run":
        return _cmd_run(args, client_factory=client_factory or _default_client_factory)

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
        "--api-key",
        default=None,
        help="Anthropic API key. Defaults to ANTHROPIC_API_KEY env var.",
    )

    sub.add_parser("version", help="Print the current agent version hash and exit")

    return parser


def _cmd_run(args: argparse.Namespace, *, client_factory: ClientFactory) -> int:
    script = _load_prospect_script(args.prospect_script)
    api_key = args.api_key or os.environ.get("ANTHROPIC_API_KEY")
    client = client_factory(api_key)

    runner = ConversationRunner(
        prospect_callback=_make_scripted_callback(script),
        system_prompt=assemble_system_prompt(),
        client=client,
        max_turns=args.max_turns,
    )

    result = runner.run()
    run_dir = _make_run_dir(args.output_dir)
    _write_artifacts(run_dir, result)

    print(f"Run wrote to: {run_dir}")
    print(f"  termination_reason: {result.termination_reason}")
    if result.error:
        print(f"  error: {result.error}")
    return 0 if result.termination_reason != "agent_error" else 3


def _default_client_factory(api_key: str | None) -> _AnthropicClient:
    """Construct a real Anthropic client. Imported lazily so the CLI test suite
    does not require the anthropic package to be importable for paths that don't
    instantiate the real client.
    """
    if not api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY not set; pass --api-key or export the env var"
        )
    import anthropic

    return anthropic.Anthropic(api_key=api_key)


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
    state = {"index": 0}

    def callback(transcript: list[Turn]) -> str | None:
        if state["index"] >= len(script):
            return None
        text = script[state["index"]]
        state["index"] += 1
        return text

    return callback


def _make_run_dir(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    version = compute_agent_version()
    run_dir = output_dir / f"{timestamp}-{version}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def _write_artifacts(run_dir: Path, result: CallResult) -> None:
    """Write transcript.jsonl, result.json, and version.txt."""
    version = compute_agent_version()
    full_version = compute_agent_version_full()

    transcript_path = run_dir / "transcript.jsonl"
    with transcript_path.open("w", encoding="utf-8") as fh:
        for turn in result.transcript:
            fh.write(turn.model_dump_json() + "\n")

    result_payload: dict[str, Any] = {
        "version": version,
        "version_full": full_version,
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
        f"{version}\n{full_version}\n", encoding="utf-8"
    )


if __name__ == "__main__":
    sys.exit(main())
