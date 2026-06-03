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
import sys
from pathlib import Path
from typing import Callable

from sales_agent.artifacts import build_result_payload, make_run_dir, write_artifacts
from sales_agent.core.conversation import (
    ConversationRunner,
    DEFAULT_MAX_TURNS,
)
from sales_agent.core.turn import EnvelopeModel, Turn
from sales_agent.memory import (
    FileMemoryStore,
    prior_turns_as_turns,
    record_after_call,
    seed_state_from_record,
)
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
    run_parser.add_argument(
        "--lead-id",
        default=None,
        help="Lead identifier for cross-call memory. When set, prior discovery + "
        "transcript for this lead are loaded before the call and saved after, so a "
        "returning lead is not re-asked for facts it already gave.",
    )
    run_parser.add_argument(
        "--memory-dir",
        type=Path,
        default=None,
        help="Directory for per-lead memory files (default: runs/memory).",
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

    # Cross-call memory: load this lead's prior state/transcript (if any) and seed
    # the runner so it skips already-answered discovery and has conversational
    # continuity. No --lead-id → single-call semantics, unchanged.
    lead_id = args.lead_id
    store = None
    prior_record = None
    if lead_id:
        store = FileMemoryStore(args.memory_dir) if args.memory_dir else FileMemoryStore()
        prior_record = store.load(lead_id)

    runner = ConversationRunner(
        prospect_callback=_make_scripted_callback(script),
        system_prompt=assemble_system_prompt(),
        model=model,
        max_turns=args.max_turns,
        initial_state=seed_state_from_record(prior_record) if prior_record else None,
        prior_transcript=prior_turns_as_turns(prior_record) if prior_record else None,
    )
    if prior_record:
        print(
            f"Loaded memory for lead {lead_id!r}: "
            f"{prior_record.call_count} prior call(s), "
            f"carried discovery={prior_record.discovery.model_dump(exclude_none=True)}"
        )

    result = runner.run()
    run_dir = make_run_dir(args.output_dir, version)
    payload = build_result_payload(
        result,
        version=version,
        version_full=version_full,
        lead_id=lead_id,
        prior_call_count=prior_record.call_count if prior_record else (0 if lead_id else None),
    )
    write_artifacts(
        run_dir, result.transcript, payload, version=version, version_full=version_full
    )

    if store is not None and lead_id:
        store.save(record_after_call(prior_record, lead_id, result))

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


if __name__ == "__main__":
    sys.exit(main())
