"""Command-line entry point for the synthetic-prospect harness.

Subcommands:

- ``harness run --persona <id> --output-dir <path> [--max-turns N]``
  Runs one synthetic call: the persona's prospect LLM against the sales agent,
  scored deterministically, with artifacts written to a timestamped run dir.

- ``harness list-personas``
  Lists the checked-in personas (id + archetype).

There is intentionally no ``--agent-version`` flag. Agent versioning is a content
hash of the (prompt + KB) bundle, computed at run time; the harness records
whatever version the agent currently hashes to. To compare versions, edit the
prompt/KB files and re-run — each run is tagged with the version it ran against.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Callable

from harness.persona import PersonaError, list_personas, load_persona
from harness.prospect import ProspectModel, ProspectReply
from harness.runner import RunOutcome, run_synthetic_call
from harness.scoring import DISCOVERY_FIELDS, Scorecard
from sales_agent.contracts.envelope import Envelope
from sales_agent.core.turn import EnvelopeModel
from sales_agent.providers.chat import build_structured_model

logger = logging.getLogger(__name__)

# Builds the (agent_model, prospect_model) pair from parsed args. Injectable so
# tests supply fake runnables instead of a live provider.
ModelFactory = Callable[[argparse.Namespace], "tuple[EnvelopeModel, ProspectModel]"]

_AGENT_VERSION_NOTE = (
    "Note: there is no --agent-version flag. The agent version is a content hash "
    "of the prompt+KB bundle, computed at run time and recorded with each run. "
    "To compare versions, edit the prompt/KB and re-run."
)


def main(
    argv: list[str] | None = None,
    *,
    model_factory: ModelFactory | None = None,
) -> int:
    """CLI entry point. Returns process exit code.

    ``model_factory`` lets tests inject fake runnables without a live provider.
    Production callers should not pass it.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "list-personas":
        return _cmd_list_personas(args)

    if args.command == "run":
        return _cmd_run(args, model_factory=model_factory or _default_model_factory)

    parser.print_help()
    return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harness",
        description="Nerdy synthetic-prospect evaluation harness (text mode)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser(
        "run",
        help="Run one synthetic call against a persona",
        epilog=_AGENT_VERSION_NOTE,
    )
    run_parser.add_argument(
        "--persona", required=True, help="Persona id (filename stem in the personas dir)"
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
        default=None,
        help="Override the turn cap (defaults to persona max_turns, else the agent default)",
    )
    run_parser.add_argument(
        "--personas-dir",
        type=Path,
        default=None,
        help="Directory to load personas from (defaults to the repo personas/ dir)",
    )
    run_parser.add_argument(
        "--provider",
        default=None,
        help="LLM provider: openai (default) or anthropic. Falls back to SALES_AGENT_PROVIDER env var.",
    )
    run_parser.add_argument(
        "--model",
        default=None,
        help="Model name override (defaults to the provider's default). Used for both agent and prospect.",
    )
    run_parser.add_argument(
        "--api-key",
        default=None,
        help="Provider API key. Defaults to the provider's conventional env var.",
    )

    sub.add_parser("list-personas", help="List available personas and exit")

    return parser


def _cmd_list_personas(args: argparse.Namespace) -> int:
    personas_dir = getattr(args, "personas_dir", None)
    ids = list_personas(personas_dir)
    if not ids:
        print("No personas found.")
        return 1
    had_failure = False
    for pid in ids:
        try:
            persona = load_persona(pid, personas_dir)
            print(f"{pid}\t{persona.archetype}")
        except PersonaError as exc:
            print(f"{pid}\t(failed to load: {exc})", file=sys.stderr)
            had_failure = True
    # A corrupt persona must surface a nonzero exit so CI / scripts gating on
    # `harness list-personas` see the library breakage.
    return 1 if had_failure else 0


def _cmd_run(args: argparse.Namespace, *, model_factory: ModelFactory) -> int:
    if args.max_turns is not None and args.max_turns < 1:
        print(
            f"error: --max-turns must be >= 1, got {args.max_turns}", file=sys.stderr
        )
        return 1
    try:
        persona = load_persona(args.persona, args.personas_dir)
    except PersonaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    agent_model, prospect_model = model_factory(args)

    outcome = run_synthetic_call(
        persona,
        args.output_dir,
        agent_model=agent_model,
        prospect_model=prospect_model,
        max_turns=args.max_turns,
    )
    _print_outcome(outcome)
    return 3 if outcome.call_result.termination_reason == "agent_error" else 0


def _print_outcome(outcome: RunOutcome) -> None:
    print(f"Run wrote to: {outcome.run_dir}")
    print(f"  persona: {outcome.persona_id}")
    print(f"  agent version: {outcome.version}")
    print(f"  termination_reason: {outcome.call_result.termination_reason}")
    print(f"  {_scorecard_summary(outcome.scorecard)}")
    if outcome.call_result.error:
        print(f"  error: {outcome.call_result.error}")


def _scorecard_summary(card: Scorecard) -> str:
    captured = sum(1 for f in DISCOVERY_FIELDS if card.discovery_captured.get(f))
    return (
        f"scores: discovery {captured}/{len(DISCOVERY_FIELDS)} | "
        f"objection={card.objection_surfaced} | true_need={card.true_need_reframed} | "
        f"booked={card.booked} | escalated={card.escalated} | leak={card.leak_suspected}"
    )


def _default_model_factory(
    args: argparse.Namespace,
) -> tuple[EnvelopeModel, ProspectModel]:
    """Build (agent_model, prospect_model) from CLI args against a live provider."""
    agent_model = build_structured_model(
        Envelope, provider=args.provider, model=args.model, api_key=args.api_key
    )
    prospect_model = build_structured_model(
        ProspectReply, provider=args.provider, model=args.model, api_key=args.api_key
    )
    return agent_model, prospect_model


if __name__ == "__main__":
    sys.exit(main())
