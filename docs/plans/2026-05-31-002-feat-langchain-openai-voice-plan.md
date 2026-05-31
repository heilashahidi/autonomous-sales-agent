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

### U5. Voice path (cascade I/O adapter) + web demo — eng-reviewed 2026-05-31

**Goal:** Real-time voice with barge-in over a web channel for demo. A prospect
speaks into the browser; the agent replies in **ElevenLabs "Hallie"**
(`jpICOesdLlRSc39O1UB5`); the prospect can interrupt mid-sentence.

**Architecture decision (locked): CASCADE I/O ADAPTER — NOT speech-to-speech.**
Voice is an I/O adapter wrapped around the *existing text agent*, exactly where
`contracts/envelope.py:2-7` says it should be. The graded pillars (structured
`Envelope`, events, `AgentState`, agent-version hash, harness scoring) survive
intact because the brain (`run_turn`) does not change.

> Rejected: OpenAI Realtime / speech-to-speech. It re-implements the turn loop
> outside `run_turn`, forces the strict envelope onto a speech model every turn,
> spends an innovation token on a brand-new API (the old Realtime beta was removed
> 2026-05-12), and forces rework of prompt assembly + version hash + harness compat.
> Highest blast radius for a demo.

```
 BROWSER (web/app.js)                        SERVER (FastAPI, voice/)
 ┌───────────────────────┐                  ┌──────────────────────────────────┐
 │ mic ─▶ client VAD ─────┼── WS: PCM/Opus ─▶│ voice/transcriber.py (OpenAI STT) │
 │                        │   + "interrupt"  │        │ final transcript           │
 │ speaker ◀── WS: audio ─┼◀──── chunks ─────┤        ▼                            │
 │   ▲ flush on barge-in  │                  │ voice/driver.py                    │
 └───────────────────────┘                  │   prospect_callback ─▶ ConversationRunner.run() (in executor)
                                             │   on_agent_turn(env, is_terminal) ◀─┘  (NEW minimal hook)
                                             │        │ speak env.text via…         │
                                             │        ▼                             │
                                             │ voice/speaker.py (ElevenLabs WS,     │
                                             │   eleven_flash_v2_5, Hallie) ────────┘
                                             └──────────────────────────────────┘
   barge-in: client VAD fires ▶ WS "interrupt" ▶ driver aborts ElevenLabs stream
             + flushes browser buffer; records spoken_text (partial actually played)
```

**Concurrency (locked): adapter, brain unchanged + ONE additive runner hook.**
The synchronous `ConversationRunner.run()` runs in a thread/executor off the async
WS loop. The voice `prospect_callback` blocks until STT yields a final transcript
(or returns `None` on hangup / long-silence). `run_turn` is **byte-identical**.

The review's original "runner 100% unchanged" was an error caught by the outside
voice: the runner **returns on a terminal envelope without calling the callback
again** (`conversation.py:176-177`), so the closing "I've booked your trial" would
never be voiced. Fix: add **one optional additive hook** to `ConversationRunner`:

```python
# conversation.py — additive, default no-op. Harness/CLI pass nothing.
OnAgentTurn = Callable[[Envelope, bool], None]  # (envelope, is_terminal)
def __init__(self, ..., on_agent_turn: OnAgentTurn | None = None): ...
# fired right after each agent envelope is appended, incl. the terminal one.
```

- `run_turn` untouched; `compute_agent_version` reads prompt+KB+playbook, **not**
  the runner signature → **agent-version hash unchanged**.
- Harness & text CLI pass no hook (default no-op) → their artifacts stay
  byte-identical (regression-tested in U5a).
- The voice driver's `on_agent_turn` speaks `envelope.text` via ElevenLabs and
  decides barge-in policy from `is_terminal` (the runner hands it terminality, so
  the driver never parses `events` itself — no abstraction leak).

**Transport (locked): WebSocket + client-side VAD** (not WebRTC). No SDP/ICE/STUN;
trivial to stand up and debug on localhost; barge-in is a client-sent `interrupt`
message. Transport sits behind a driver-side interface so cloud/WebRTC is a later
swap (TODOS).

**Barge-in semantics (locked):**
- **`spoken_text` lives in a driver-side map** `{turn_index: partial_text}`, **not**
  on the frozen `Turn` — keeps `Turn` immutable and the artifact regression clean.
  Merged into `transcript.jsonl` only on the voice path at write time.
- **Non-terminal turn:** barge-in aborts the ElevenLabs stream, flushes the browser
  buffer, records the partial spoken text; the next `prospect_callback` returns the
  interrupting utterance.
- **Terminal turn (book_trial/escalate):** barge-in suppressed — `on_agent_turn`
  plays to completion so the booking/escalation confirmation is always fully heard,
  and `result.json` never logs a `booked` the prospect cut off.
- **Scorer impact: none.** `harness/scoring.py:62-76` reads `final_state` +
  `disclosures`, never the transcript text.

**Silence vs thinking (folded from outside voice #5):** a human pausing to think
must NOT end the call. Use a generous VAD silence threshold; on extended silence,
the driver emits a re-prompt ("Are you still there?") **before** returning `None`.
Only a true hangup / WS-close / post-reprompt silence terminates as `prospect_ended`.

**Latency (locked): accept + mask + cache.** Structured output buffers the whole
turn (`text` is a tool-call argument), so `envelope.text` cannot be token-streamed.
First-audio is LLM-bound at ~2-4s — and **worse with a validation retry**
(`MAX_VALIDATION_RETRIES=2`): a single retry → ~4-8s (outside voice #6). The
`<600ms` figure is not reachable with a per-turn structured call; **do not claim it**.
Mitigations: OpenAI automatic prompt caching on the ~7-10k-token system prefix
(helps TTFT + cost on the default provider; **not a guaranteed sub-second lever** —
outside voice #7), a **filler utterance fired on every turn** ("let me pull that
up…") plus an on-screen "thinking" indicator. Escalation lever (`stream-first-
sentence`) parked in TODOS.

**Concurrency reliability (folded from outside voice #4):** a thread blocked in
`model.invoke()` cannot be cancelled if the prospect hangs up mid-LLM-call; it
leaks until the HTTP call returns. Acceptable for the **single-session demo**
(documented assumption) + a client-side timeout on the chat model so a hung call
fails fast. Multi-session hardening is a TODO, not U5.

#### Implementation sub-units

- **U5a — Extract `sales_agent/artifacts.py` FIRST, independently** (outside voice
  #8; closes TODOS P3). Pull `_make_run_dir` + `_write_artifacts` out of
  `sales_agent/cli.py` and `harness/runner.py` into one module writing the base
  shape (`transcript.jsonl`, `result.json` = version/final_state/audit_log/error,
  `version.txt`). `cli.py` and `harness/runner.py` refactor onto it; harness layers
  `persona_id` + `scores` on top. **Zero voice risk; land + regression-test before
  any voice code.**
  **Files:** `src/sales_agent/artifacts.py` (new), `src/sales_agent/cli.py`,
  `src/harness/runner.py`, `tests/test_artifacts.py` (new),
  `tests/test_cli.py`, `tests/harness/test_runner.py`.

- **U5b — Runner hook.** Add the optional `on_agent_turn` callback to
  `ConversationRunner` (additive, default no-op). **Files:** `core/conversation.py`,
  `tests/core/test_conversation.py`.

- **U5c — Voice adapters behind protocols.** `Transcriber` (OpenAI streaming STT)
  and `Speaker` (ElevenLabs WS, `eleven_flash_v2_5`, voice `jpICOesdLlRSc39O1UB5`)
  protocols + live impls, mirroring the `providers/chat.py` seam so both are
  injectable/fakeable. **Files:** `src/voice/__init__.py`, `src/voice/transcriber.py`,
  `src/voice/speaker.py`, `tests/voice/test_transcriber.py`,
  `tests/voice/test_speaker.py`. **Env:** `ELEVENLABS_API_KEY` in `.env` (gated).

- **U5d — Voice driver.** Bridges audio session ↔ runner: blocking
  `prospect_callback`, `on_agent_turn` TTS + barge-in policy, `spoken_text` side-map,
  silence/re-prompt logic, runner-in-executor + chat-model timeout. **Files:**
  `src/voice/driver.py`, `tests/voice/test_driver.py`.

- **U5e — FastAPI WS server.** Session lifecycle, WS audio in/out, `interrupt`
  message. **Files:** `src/voice/server.py`, `tests/voice/test_server.py`.

- **U5f — Web front-end.** Vanilla JS: mic capture, client VAD, WS streaming, audio
  playback + flush-on-barge-in, "thinking" indicator. **Files:** `web/index.html`,
  `web/app.js`. **Run path (distribution):** documented local launch
  (`uvicorn voice.server:app` + open `web/index.html`); cloud deploy = **Railway**
  (see TODOS P2 — WS support + HTTPS public URL, which `getUserMedia` requires).

  **Design (locked via /plan-design-review 2026-05-31; see `DESIGN.md` + approved
  sketch):** Navy + gold Nerdy brand (navy = structure/actions, gold = live-state
  energy, graphic-only). Single **orb hero** that morphs per WS control message
  (idle → listening rings → thinking dots → speaking bars). Hallie identity =
  monogram + "Your Nerdy learning advisor" + live status dot. **Transcript always
  visible below the orb**, grows with the conversation. **Outcome-specific terminal
  states** — booked is the hero payoff (gold check, "Trial booked!", subject/grade
  recap, next step); escalated / ended / error each get their own. **"Type instead"
  text fallback** feeding the same agent-turn path (mic-less graders / quiet rooms /
  non-speech a11y). Mic-permission + connection-dropped are first-class designed
  cards. Type: Fraunces (display) + Plus Jakarta Sans (UI). A11y: ≥16px body, ≥4.5:1
  contrast, ≥44px targets, ARIA live region announcing state + new transcript turns.

#### Test plan (U5)
Offline by default, mirroring the existing 198-test convention:
- **Fakes:** `FakeTranscriber` (queue final transcripts / raise), `FakeSpeaker`
  (record spoken chunks / honor abort), fake WS — no network in the suite.
- **Driver unit (★★★):** final transcript → text; silence-timeout → re-prompt →
  `None`; non-terminal barge-in truncates + records partial; **terminal turn plays
  to completion, barge-in suppressed**; `EnvelopeGenerationError` → `agent_error`.
- **Speaker unit (★★):** WS stream chunks; abort mid-stream on interrupt; bad/missing
  `ELEVENLABS_API_KEY` → clear error.
- **REGRESSION (IRON RULE):** `cli.py` and `harness/runner.py` `result.json` +
  `transcript.jsonl` **byte-identical** across the U5a extraction.
- **E2E (Playwright smoke):** WS round-trip (canned audio → agent audio back) +
  one barge-in interrupt → playback flush, against a fake/echo backend.
- Real STT/TTS smokes are **manual**, gated on `OPENAI_API_KEY` + `ELEVENLABS_API_KEY`.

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
- Cloud deploy — TODOS P2.
- RAG retriever — KB too small.
- `stream-first-sentence` latency hybrid — TODOS (escalation if masked latency feels slow).
- WebRTC transport — TODOS P2 (cloud/production swap behind the driver's transport interface).
- Multi-session concurrency hardening (thread cancellation) — TODOS (demo is single-session).

## U5 — NOT in scope

- **Speech-to-speech / OpenAI Realtime** — rejected on blast radius (see U5 architecture).
- **WebRTC for the demo** — WebSocket is enough for localhost; WebRTC is the cloud path (TODOS).
- **Token-streamed agent text** — impossible while `text` is a tool-call argument; would
  require leaving structured output. Parked as `stream-first-sentence` (TODOS).
- **Persona scoring of live voice calls** — a real human prospect has no ground truth;
  voice writes the CLI-shape artifacts only (no `scores` block).
- **Multi-session/production server** — single-session demo; thread-cancellation +
  scaling deferred (TODOS).
- **Cloud hosting** — local/Docker run for the demo; public URL is TODOS P2.
- **Full JS unit suite** — Playwright smoke of the critical path only.

## U5 — What already exists (reused, not rebuilt)

- **`core/turn.py:run_turn`** — the agent brain. Reused byte-identical; voice adds no agent logic.
- **`core/conversation.py:ConversationRunner`** — lifecycle/termination/alternation. Reused;
  gains ONE additive optional `on_agent_turn` hook (default no-op). `prospect_callback` is the
  STT injection seam.
- **`contracts/envelope.py` `text` field** — already first-declared "for streaming-voice
  migration" (`envelope.py:2-7`). This is that migration. The TTS source.
- **`providers/chat.py`** — chat provider seam; untouched. Voice adds *parallel* STT/TTS seams.
- **`sales_agent/cli.py` + `harness/runner.py` artifact writers** — currently duplicated;
  U5a extracts them into `sales_agent/artifacts.py` and voice reuses it.
- **`harness/scoring.py`** — unaffected (reads `final_state`/`disclosures`, not transcript).

## U5 — Failure modes

| Codepath | Realistic prod failure | Test? | Error handling? | User sees |
|----------|------------------------|-------|-----------------|-----------|
| STT (transcriber) | API error / network drop mid-stream | ✅ unit | terminate as `agent_error` | "lost you, hanging up" message |
| ElevenLabs (speaker) | bad/missing key, WS drop | ✅ unit | clear startup error / fail turn | silence + on-screen error |
| Driver / barge-in | interrupt races TTS abort | ✅ unit | abort + flush; partial recorded | TTS stops promptly |
| Terminal-turn barge-in | prospect cuts off "booked" | ✅ unit | suppressed, plays to completion | full confirmation heard |
| Runner in executor | hangup mid-`model.invoke()` | ⚠️ documented | chat-model timeout; thread drains | call ends after timeout |
| Silence timeout | human pauses to think | ✅ unit | re-prompt before `None` | "Are you still there?" |
| LLM turn | validation retry → 4-8s dead air | ✅ unit (latency note) | filler every turn | "let me pull that up…" + indicator |

**Critical gaps (no test AND no handling AND silent): none** — every path above has either a
test, error handling, or an explicit documented assumption (single-session thread drain).

## Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| U5a artifacts extraction | `sales_agent/`, `harness/` | — |
| U5b runner hook | `sales_agent/core/` | U5a (shared touch of core/cli) |
| U5c voice adapters | `voice/` | — |
| U5d voice driver | `voice/` | U5b, U5c |
| U5e WS server | `voice/` | U5d |
| U5f web front-end | `web/` | U5e (contract only) |

- **Lane A:** U5a → U5b (sequential; both touch `sales_agent/`).
- **Lane B:** U5c (independent; new `voice/` adapters).
- **Lane C:** U5f front-end can scaffold against the WS message contract in parallel.
- **Execution:** launch A + B + C-scaffold in parallel worktrees; merge A+B; then U5d → U5e
  (sequential, all in `voice/`); integrate U5f.
- **Conflict flag:** U5c/U5d/U5e all touch `voice/` — keep them in ONE lane (sequential) to
  avoid merge churn. Only A (sales_agent/harness) and B (voice adapters) are truly parallel.

## Implementation Tasks
Synthesized from this review's findings. Each derives from a specific decision above.

- [ ] **T1 (P1, human: ~half day / CC: ~30min)** — `sales_agent/artifacts` — extract shared artifact writer FIRST, with byte-identical regression tests
  - Surfaced by: Code-quality #1 + outside voice #8 — land independently before voice
  - Files: `src/sales_agent/artifacts.py`, `src/sales_agent/cli.py`, `src/harness/runner.py`, `tests/test_artifacts.py`
  - Verify: `pytest` — cli/harness `result.json` + `transcript.jsonl` unchanged
- [ ] **T2 (P1, human: ~half day / CC: ~30min)** — `core/conversation.py` — add additive optional `on_agent_turn(envelope, is_terminal)` hook (default no-op)
  - Surfaced by: A2 correction (outside voice #2) — runner must expose a turn hook incl. terminal
  - Files: `src/sales_agent/core/conversation.py`, `tests/core/test_conversation.py`
  - Verify: harness/CLI green with no hook; version hash unchanged
- [ ] **T3 (P1, human: ~1 day / CC: ~1hr)** — `voice/` — `Transcriber` (OpenAI STT) + `Speaker` (ElevenLabs WS, flash, Hallie) behind protocols + offline fakes
  - Surfaced by: D1 cascade + A5 ElevenLabs
  - Files: `src/voice/transcriber.py`, `src/voice/speaker.py`, `tests/voice/test_*.py`
  - Verify: `pytest tests/voice` with fakes; manual smoke gated on keys
- [ ] **T4 (P1, human: ~1-2 days / CC: ~1hr)** — `voice/driver.py` — prospect_callback + on_agent_turn TTS, barge-in policy, spoken_text side-map, silence re-prompt, executor + timeout
  - Surfaced by: A4 barge-in + finding #4/#5 (cancellation, silence)
  - Files: `src/voice/driver.py`, `tests/voice/test_driver.py`
  - Verify: terminal-turn-protected + non-terminal-truncate unit tests
- [ ] **T5 (P1, human: ~1-2 days / CC: ~1hr)** — `voice/server.py` + `web/` — FastAPI WS + vanilla-JS mic/VAD/playback + thinking indicator + filler
  - Surfaced by: A3 transport + P1 masking
  - Files: `src/voice/server.py`, `web/index.html`, `web/app.js`, `tests/voice/test_server.py`
  - Verify: Playwright smoke (round-trip + barge-in flush) against fake backend
- [ ] **T6 (P2, human: ~5min / CC: ~2min)** — `TODOS.md` — capture `stream-first-sentence` + WebRTC + multi-session hardening
  - Surfaced by: TODOS pass + outside voice #4
  - Files: `TODOS.md`
  - Verify: entries present with context

## Approved Mockups

| Screen | Mockup Path | Direction | Notes |
|--------|-------------|-----------|-------|
| Voice screen (U5f) | `~/.gstack/projects/heilashahidi-autonomous-sales-agent/designs/voice-screen-20260531/voice-screen-sketch.html` | Navy+gold orb-hero voice UI; states map to WS control messages | Hand-built HTML sketch (AI image gen blocked on OpenAI org verification). Tokens → `DESIGN.md`. |

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 1 | clean | 9 proposals, 6 accepted, 3 deferred |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 2 | clean | U5: 9 decisions locked, 0 critical gaps |
| Codex Review | `/codex review` | Independent 2nd opinion | 1 | issues_found | Claude subagent (Codex not installed); 8 findings, A2 correction applied |
| Design Review | `/plan-design-review` | UI/UX gaps | 1 | clean | U5f voice screen: 2.5/10 → 9/10, 6 decisions, sketch approved |

- **Eng review scope (this run):** U5 real-time voice — fleshed the stub into 6 sub-units.
- **Decisions locked (U5):** (1) cascade I/O adapter, not speech-to-speech; (2) sync runner in
  executor + ONE additive `on_agent_turn` hook — `run_turn` byte-identical, version hash
  unchanged; (3) WebSocket + client VAD; (4) `spoken_text` in a driver-side map, non-terminal
  barge-in truncates, terminal turns play to completion; (5) ElevenLabs WS streaming,
  `eleven_flash_v2_5`, voice "Hallie" `jpICOesdLlRSc39O1UB5`; (6) extract `sales_agent.artifacts`
  first (U5a); (7) Playwright smoke + offline fakes + byte-identical regression; (8) accept+mask+
  cache latency (~2-4s, LLM-bound), `stream-first-sentence` parked.
- **CROSS-MODEL:** outside voice (Claude subagent) overturned the original "runner unchanged"
  premise — correct: the runner returns on a terminal envelope without re-calling the callback
  (`conversation.py:176-177`). Resolved by the additive `on_agent_turn` hook. Findings #4/#5/#6/#7/#8
  folded in as refinements (timeout, silence re-prompt, retry-latency note, softened caching claim,
  artifacts-first sequencing).
- **Flagged (carried):** ElevenLabs is off the PRD's suggested stack list — note in the limitations
  memo (rides TODOS P1 bindingness). The fabricated "free-trial" KB fix (TODOS P3) is now *spoken
  aloud* in the demo — keep out of the demo KB until Nerdy confirms policy.
- **DESIGN:** U5f voice screen reviewed (navy+gold orb, transcript-always-visible,
  outcome-specific terminal states, type-instead fallback, first-class error states);
  tokens locked into `DESIGN.md`; approved sketch at
  `~/.gstack/projects/heilashahidi-autonomous-sales-agent/designs/voice-screen-20260531/voice-screen-sketch.html`.
- **UNRESOLVED:** none.
- **VERDICT:** ENG + DESIGN CLEARED — ready to implement (U5a → U5b → U5c/d/e → U5f).
  CEO review clear. Deploy target = Railway (TODOS P2).
