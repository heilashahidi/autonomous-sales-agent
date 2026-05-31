---
title: "feat: Layer 1 — LangChain orchestration + OpenAI default + voice"
type: feat
status: active
date: 2026-05-31
origin: docs/ROADMAP.md
---

# feat: Layer 1 — LangChain orchestration + OpenAI default + voice

## Summary

Refactor the agent's provider seam onto **LangChain** chat models so the agent is
provider-agnostic, make **OpenAI** the default (Anthropic the fallback), then add
a **real-time voice** path (OpenAI Realtime / STS) with a minimal web demo. One
effort satisfies three PRD items (voice, OpenAI, LangChain) plus sets up cross-call
memory (L2). The agent's envelope contract, `ConversationRunner`, harness, and
scorer are unchanged behind the seam.

## Architecture

Today: `core/turn.py` calls `client.messages.create(...)` (Anthropic SDK) and
hand-parses the forced-tool-use block into an `Envelope`. The `AnthropicClient`
Protocol (`client.py`) is the seam.

Target: a provider-agnostic structured-output runnable.

```
core/turn.py ──▶ providers.chat.build_structured_model(Envelope, provider, model)
                      │
                      ├─ provider="openai"    → ChatOpenAI(...).with_structured_output(Envelope)
                      └─ provider="anthropic" → ChatAnthropic(...).with_structured_output(Envelope)
                      ▼
                 Runnable[ list[BaseMessage] ] -> Envelope   (validated Pydantic)
```

`with_structured_output(Envelope)` owns the tool-calling + parsing that
`_envelope_tool_spec` / `_extract_tool_input` do by hand today. Same for the
harness prospect (`ProspectReply`).

## Implementation Units

### U1. Provider abstraction module (this sprint)
**Goal:** A LangChain-backed factory that returns a structured-output runnable for
a given Pydantic schema + provider, plus a provider-selection helper.
**Files:** `src/sales_agent/providers/__init__.py`, `src/sales_agent/providers/chat.py`,
`tests/providers/test_chat.py`.
**Approach:** `build_structured_model(schema, *, provider, model, api_key, temperature)`.
Provider factory maps `"openai"`→`ChatOpenAI`, `"anthropic"`→`ChatAnthropic`.
Default provider resolved from arg → env (`SALES_AGENT_PROVIDER`) → `"openai"`.
**Test:** use LangChain's fake/generic chat model (or a stub Runnable) to assert the
factory returns a runnable that yields a validated schema instance; unknown provider
raises a clear error; default resolution order honored. No network.

### U2. Migrate `run_turn` to the abstraction (eng-reviewed 2026-05-31)
**Goal:** `run_turn` builds LangChain messages and calls an **injected structured
runnable**; keep retry → `EnvelopeGenerationError` semantics.

**Seam decision (locked, Option A):** `ConversationRunner` builds the runnable once
via `build_structured_model(Envelope, provider=..., model=...)` and injects it into
`run_turn` in place of the `AnthropicClient` `client` param. Same DI shape as today
(the runner already injects `client`). Provider/model resolved at the CLI boundary
(default OpenAI, Anthropic fallback) and threaded through the runner constructor.

**Retry preservation:** the explicit retry loop stays in `run_turn`. On a
parse/validation error from `runnable.invoke(messages)` (LangChain raises
`OutputParserException` / pydantic `ValidationError`), append a correction message
to `messages` and re-invoke, up to `MAX_VALIDATION_RETRIES`; exhaustion raises
`EnvelopeGenerationError` (unchanged). SDK/network exceptions wrap into
`EnvelopeGenerationError` (unchanged). Message assembly (state snapshot, transcript
window, latest-prospect-turn) is unchanged — it just emits LangChain
`SystemMessage`/`HumanMessage` instead of an SDK `messages` list.

**Contract invariance:** `Envelope`/`Event`/`AgentState` schemas and
`compute_agent_version` are untouched — only the call mechanism changes. The
agent-version hash stays byte-identical (prompt+KB+playbook unchanged).

**Files:** `core/turn.py`, `core/conversation.py` (constructor: `client` → `model`
runnable), `cli.py` (build runnable from provider/model), `tests/core/test_turn.py`,
`tests/core/test_conversation.py`, `tests/test_cli.py`, `tests/conftest.py`.

**Test strategy:** add `FakeStructuredRunnable` to `tests/conftest.py` — a
`langchain_core.runnables.Runnable` (or `RunnableLambda` wrapper) exposing the same
ergonomics as today's `MockAnthropicClient`: `queue_envelope(dict|Envelope)`,
`queue_raise(exc)`, and a `.calls` record for asserting message assembly. The 203
tests migrate by swapping `MockAnthropicClient` for `FakeStructuredRunnable` in the
injection seat; assertions on `final_state`/events/termination stay as-is. No
network in the suite.

**Risk:** highest-churn unit. Land as its own reviewed commit; full suite green
before U3.

### U3. Migrate harness prospect to the abstraction
Same Option-A pattern with `ProspectReply`: `SyntheticProspect` holds an injected
runnable from `build_structured_model(ProspectReply, provider=...)`; the retry loop
and `ProspectGenerationError` semantics are preserved; `disclosures` recording is
unchanged. The harness conftest's `MockProspectClient` / `MockDualClient` become
fake runnables (or a dual fake that returns `Envelope` for the agent seat and
`ProspectReply` for the prospect seat). `build_prospect_callback` keeps its
signature but takes a runnable instead of a raw client.
**Files:** `src/harness/prospect.py`, `src/harness/runner.py` (build prospect
runnable), `src/harness/cli.py`, `tests/harness/conftest.py`, `tests/harness/*`.

### Test double — shared note (U2 + U3)
The fake must satisfy LangChain's `Runnable` interface for the bits `run_turn`/
prospect use (`.invoke(messages)`), not the full SDK surface. A queue-backed
`RunnableLambda` is the lightest form. Keep one fake per output type (Envelope,
ProspectReply); the dual-seat harness fake dispatches by which schema was bound.

### U4. OpenAI default + real smoke
**Goal:** OpenAI is the default provider; re-run the harness baseline on OpenAI.
**Gate:** requires `OPENAI_API_KEY` in `.env` — **present (user added 2026-05-31).**

### U5. Voice path (OpenAI Realtime / STS) + web demo
**Goal:** Real-time bidirectional voice with barge-in over a web channel for demo.
**Approach:** OpenAI Realtime API session bridging mic↔model↔speaker; the agent's
turn logic drives the conversation; transcript/events still captured. Minimal web
front-end (satisfies "web for demo purposes" + JS).
**Note:** largest unit; own plan section once U2–U4 land.

## Schema-compatibility risk (flagged in eng review — highest feasibility risk)

The `Envelope` schema is strict in ways OpenAI structured outputs may not accept
verbatim: `events` is a **discriminated union** (oneOf + discriminator) and every
model is `extra="forbid"` (→ `additionalProperties:false`). OpenAI's strict
structured-output mode has historically had limits on `oneOf`/`anyOf`, nested
`additionalProperties`, and required-field handling. Anthropic tool-use is more
permissive, which is why the hand-rolled path worked.

**Plan:** during U2, validate `build_structured_model(Envelope, provider="openai")`
round-trips a multi-event envelope. If OpenAI's strict mode rejects the schema,
fall back in this order: (1) `with_structured_output(Envelope, method="function_calling")`
(looser than strict JSON-schema mode); (2) a thin "loose envelope" schema for the
LLM boundary that re-validates into the strict `Envelope` immediately after parse
(keeps the strict contract internally while giving the model a schema it accepts).
Do NOT relax the strict `Envelope` itself — the closed schema is load-bearing for
harness scoring. This validation is a U2 acceptance gate, not a U4 surprise.

## Test strategy

All units stay mock/fake-based (no network in the suite), matching the existing
convention. Real-LLM smokes (OpenAI text, then voice) are manual, gated on
`OPENAI_API_KEY`. The 192 existing tests must stay green through U2's seam swap.

## Deferred / gated

- TensorFlow confidence model (L5) — gated on confirming the stack list is binding.
- Cloud deploy — TODOS.
- RAG retriever — KB too small.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 1 | clean | 9 proposals, 6 accepted, 3 deferred |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | clean | 1 issue (schema-compat risk), 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |

- **Eng review scope:** U2/U3 migration onto the LangChain provider seam.
- **Decision locked:** Option A — inject the structured runnable; `FakeStructuredRunnable` test double mirrors `MockAnthropicClient` ergonomics; retry/`EnvelopeGenerationError` semantics and the envelope/event/state contracts + version hash preserved unchanged.
- **Flagged risk (confidence 7/10):** OpenAI strict structured-output may reject the strict `Envelope` (discriminated-union events + `additionalProperties:false`). Mitigation laddered in the plan (`method="function_calling"` → loose-boundary-schema-then-revalidate); made a U2 acceptance gate, not a U4 surprise.
- **UNRESOLVED:** none.
- **VERDICT:** ENG CLEARED — ready to implement U2. (CEO review also clear; design review N/A until the L3 dashboard/L5 voice UI.)
