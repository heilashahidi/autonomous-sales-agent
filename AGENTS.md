# Agent Conventions

Conventions for any AI coding agent working in this repo.

## Project shape

- Python 3.12+, managed with `uv`.
- Source under `src/sales_agent/`. Tests under `tests/`.
- Anthropic Claude Sonnet 4.6 is the v0 LLM. The contract is a JSON envelope `{text, events, state_updates}` emitted via Structured Outputs.
- The synthetic-prospect harness (separate plan, not yet built) imports the agent via the CLI in `src/sales_agent/cli.py`.

## How to iterate

The agent's behavior is a function of:
1. `src/sales_agent/prompts/v0_system.md` — the system prompt.
2. `src/sales_agent/kb/k12_tutoring.md` — the grounded knowledge base.

Most behavior changes happen by editing one of these two files and rerunning. The Python code is the contract; the prompt and KB are the behavior surface.

## Naming and style

- Conventional-commits style (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`).
- No emojis in code, docs, or commits.
- Type hints required on public functions.
- Pydantic models for any structured data crossing a boundary.
- Tests in `tests/` mirror `src/` layout: `src/sales_agent/contracts/envelope.py` → `tests/contracts/test_envelope.py`.

## Required reading before substantial work

- `STRATEGY.md` — product anchor (target problem, approach, tracks).
- `docs/brainstorms/sales-agent-v0-requirements.md` — what to build.
- `docs/brainstorms/synthetic-prospect-harness-requirements.md` — the downstream consumer.
- `docs/plans/2026-05-27-001-feat-sales-agent-v0-plan.md` — how it was built.

## Running

After U7 lands:

```bash
uv sync
uv run sales-agent run --prospect-script <path> --output-dir <path>
```

Until then, see the plan document for the implementation order.

## Project tracker

Not configured. Issues filed manually as needed.
