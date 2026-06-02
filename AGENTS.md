# Agent Conventions

Conventions for any AI coding agent working in this repo.

## Project shape

- Python 3.11+ (venv + pip; `pip install -e .`).
- Source under `src/sales_agent/` (agent), `src/harness/` (synthetic-prospect eval), `src/voice/` (voice layer). Tests under `tests/`. Voice demo front-end under `web/`.
- Provider-agnostic via LangChain (`src/sales_agent/providers/chat.py`): OpenAI is the default, Anthropic the fallback — select with `--provider`. The contract is a JSON envelope `{text, events, state_updates}` emitted via tool-calling structured output (`build_structured_model`). OpenAI's strict json_schema mode rejects the events discriminated union, so the factory uses `method="function_calling"`.
- The synthetic-prospect harness is built (`src/harness/`); it drives the agent's real `ConversationRunner` with an LLM-played persona and scores each call deterministically.
- The voice layer (`src/voice/`) is a cascade adapter around the unchanged text agent: STT → `run_turn` → ElevenLabs TTS over a FastAPI WebSocket. See `ARCHITECTURE.md`.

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

The agent, against a scripted prospect:

```bash
uv sync
uv run sales-agent run --prospect-script <path> --output-dir <path>
```

The synthetic-prospect harness, against a hand-crafted persona (text mode):

```bash
uv run harness list-personas                                   # see available personas
uv run harness run --persona test_prep_crunch --output-dir runs/
```

A harness run writes a timestamped, non-overwriting directory under
`--output-dir`, tagged with the agent's content-hash version and the persona id:
`transcript.jsonl` (every turn), `result.json` (agent `final_state`, audit log,
and the deterministic `scores` block), and `version.txt`.

The `scores` block is the per-call result row: `discovery_captured` (presence of
each of the five discovery fields), `discovery_complete`, `objection_surfaced`,
`true_need_reframed`, `booked`, `escalated`, and `leak_suspected` (a realism
sanity flag — the prospect disclosed its hidden concern on its first turn).
Discovery capture is presence-based, not value-matched; value-correctness is a
later LLM-judge layer. Voice mode (origin R5/R7) is deferred until the agent has
a real TTS/STT path — see the plan's Scope Boundaries.

Personas live in `personas/` (hand-crafted JSON). See `personas/README.md` for
the schema and authoring conventions.

## Project tracker

Not configured. Issues filed manually as needed.
