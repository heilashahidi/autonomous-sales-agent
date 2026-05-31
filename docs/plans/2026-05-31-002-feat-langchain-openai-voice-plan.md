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

### U2. Migrate `run_turn` to the abstraction (next; checkpoint before starting)
**Goal:** `run_turn` builds LangChain messages and calls the structured runnable;
keep retry → `EnvelopeGenerationError` semantics. Replace the `AnthropicClient`
param with an injected runnable (testable) or provider+model.
**Files:** `core/turn.py`, `core/conversation.py` (constructor), `cli.py`,
`tests/core/test_turn.py`, `tests/conftest.py` (mock becomes a fake runnable).
**Risk:** highest-churn unit — the 192 tests mock `messages.create`; they migrate to
mocking the runnable. Do as its own reviewed change.

### U3. Migrate harness prospect to the abstraction
**Files:** `src/harness/prospect.py`, `tests/harness/*`. Same pattern with `ProspectReply`.

### U4. OpenAI default + real smoke
**Goal:** OpenAI is the default provider; re-run the harness baseline on OpenAI.
**Gate:** requires `OPENAI_API_KEY` in `.env` (not present yet — user action).

### U5. Voice path (OpenAI Realtime / STS) + web demo
**Goal:** Real-time bidirectional voice with barge-in over a web channel for demo.
**Approach:** OpenAI Realtime API session bridging mic↔model↔speaker; the agent's
turn logic drives the conversation; transcript/events still captured. Minimal web
front-end (satisfies "web for demo purposes" + JS).
**Note:** largest unit; own plan section once U2–U4 land.

## Test strategy

All units stay mock/fake-based (no network in the suite), matching the existing
convention. Real-LLM smokes (OpenAI text, then voice) are manual, gated on
`OPENAI_API_KEY`. The 192 existing tests must stay green through U2's seam swap.

## Deferred / gated

- TensorFlow confidence model (L5) — gated on confirming the stack list is binding.
- Cloud deploy — TODOS.
- RAG retriever — KB too small.
