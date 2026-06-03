# Nerdy Autonomous Sales Agent

An autonomous voice AI sales agent for Nerdy K-12 inbound tutoring calls. Built as a Gauntlet challenge.

This repo is the v0 implementation: an all-LLM controller that handles a discovery-to-close conversation, emits structured turn output for evaluation, and is iteratively improvable via prompt edits.

## Architecture in one paragraph

Each turn, the agent receives the system prompt (with the knowledge base and sales playbook inlined), the transcript so far, the current state object, and the latest prospect utterance. It calls an LLM — **OpenAI by default, Anthropic as fallback**, via a LangChain provider seam — using tool-calling structured output, and emits a JSON envelope `{text, events, state_updates}`. A conversation runner alternates agent and prospect turns until one of five termination conditions fires (booked, escalated, prospect_ended, max_turns, agent_error). **Cross-call memory** seeds a returning lead from a per-lead store so it isn't re-asked for facts it already gave. The **synthetic-prospect harness** plays scored personas against this agent through the same runner; a **voice layer** (OpenAI speech-to-text + ElevenLabs TTS over a WebSocket) wraps the unchanged text agent so a person can talk to it; and a **KPI dashboard** (React + FastAPI) aggregates the per-call artifacts into sales KPIs with per-call transcripts and decisions.

**Full design + per-component explanation: [`ARCHITECTURE.md`](ARCHITECTURE.md).**

## Documents

- [`STRATEGY.md`](STRATEGY.md) — product strategy.
- [`docs/brainstorms/sales-agent-v0-requirements.md`](docs/brainstorms/sales-agent-v0-requirements.md) — what to build.
- [`docs/brainstorms/synthetic-prospect-harness-requirements.md`](docs/brainstorms/synthetic-prospect-harness-requirements.md) — the harness this agent talks to.
- [`docs/plans/2026-05-27-001-feat-sales-agent-v0-plan.md`](docs/plans/2026-05-27-001-feat-sales-agent-v0-plan.md) — implementation plan.
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — how the whole system works, part by part.
- [`docs/ROADMAP.md`](docs/ROADMAP.md) — PRD coverage and the layer sequence.
- [`AGENTS.md`](AGENTS.md) — conventions for AI agents working in this repo.

PRD deliverable docs:

- [`docs/RECURSIVE-IMPROVEMENT.md`](docs/RECURSIVE-IMPROVEMENT.md) — the improvement loop, end to end.
- [`docs/experiments/`](docs/experiments/) — the worked before/after (Experiment 001).
- [`docs/FAILURE-MODES.md`](docs/FAILURE-MODES.md) — where it breaks and how it's contained.
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) — what's deliberately out of scope, and why.
- [`docs/DECISION-LOG.md`](docs/DECISION-LOG.md) — the decisions of record.
- [`docs/RESEARCH-NOTES.md`](docs/RESEARCH-NOTES.md) — persona design, KPI selection, findings.

## Quickstart

```bash
pip install -e .                       # Python 3.11+ (venv + pip)
# .env (gitignored): OPENAI_API_KEY (default provider) + ELEVENLABS_API_KEY (voice)
set -a; source .env; set +a

# one scored synthetic call through the harness
harness run --persona price_pushy_algebra --provider openai --output-dir runs/

# the live voice demo (then open http://localhost:8000/)
uvicorn voice.server:app --port 8000

# the KPI dashboard over everything in runs/ (then open http://localhost:8050/)
uvicorn dashboard.server:app --port 8050

# a returning lead: same --lead-id carries discovery + history across calls
sales-agent run --prospect-script demo/scripts/01_happy_path.json \
  --output-dir runs/ --lead-id alex-rivera
```

## Layout

```
src/sales_agent/   contracts/ (Envelope, Event union, AgentState) · core/ (turn,
                   conversation runner) · providers/ (LangChain seam) · prompts/ ·
                   kb/ · playbook/ · versioning.py · artifacts.py · memory.py · cli.py
src/harness/       synthetic-prospect harness: persona, prospect, runner, scoring, cli
src/voice/         voice layer: transcriber · speaker · driver · server (WebSocket)
src/dashboard/     KPI dashboard: aggregate (pure KPIs) · server (FastAPI) · web/ (React)
web/               voice demo front-end (vanilla JS)
personas/          synthetic buyers (*.json)
tests/             mirrors src/ layout
```

Full breakdown of every component and the design decisions behind it:
[`ARCHITECTURE.md`](ARCHITECTURE.md).
