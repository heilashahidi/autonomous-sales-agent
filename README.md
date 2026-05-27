# Nerdy Autonomous Sales Agent

An autonomous voice AI sales agent for Nerdy K-12 inbound tutoring calls. Built as a Gauntlet challenge.

This repo is the v0 implementation: an all-LLM controller that handles a discovery-to-close conversation, emits structured turn output for evaluation, and is iteratively improvable via prompt edits.

## Architecture in one paragraph

Each turn, the agent receives the system prompt (with the knowledge base inlined), the transcript so far, the current state object, and the latest prospect utterance. It calls Claude Sonnet 4.6 with Structured Outputs and emits a JSON envelope `{text, events, state_updates}`. A conversation runner alternates agent and prospect turns until one of five termination conditions fires (booked, escalated, prospect_ended, max_turns, agent_error). The synthetic-prospect harness (separate effort) calls this agent through a CLI to score it.

## Documents

- [`STRATEGY.md`](STRATEGY.md) — product strategy.
- [`docs/brainstorms/sales-agent-v0-requirements.md`](docs/brainstorms/sales-agent-v0-requirements.md) — what to build.
- [`docs/brainstorms/synthetic-prospect-harness-requirements.md`](docs/brainstorms/synthetic-prospect-harness-requirements.md) — the harness this agent talks to.
- [`docs/plans/2026-05-27-001-feat-sales-agent-v0-plan.md`](docs/plans/2026-05-27-001-feat-sales-agent-v0-plan.md) — implementation plan.
- [`AGENTS.md`](AGENTS.md) — conventions for AI agents working in this repo.

## Quickstart

```bash
uv sync
export ANTHROPIC_API_KEY=...
uv run sales-agent run --prospect-script tests/fixtures/easy_path.json --output-dir runs/
```

## Layout

```
src/sales_agent/
  contracts/   # Pydantic models: Envelope, Event union, AgentState
  core/        # turn execution, conversation runner
  prompts/     # system prompt + loader
  kb/          # knowledge base content
  cli.py       # entry point for the harness
  versioning.py
tests/         # mirrors src/ layout
```
