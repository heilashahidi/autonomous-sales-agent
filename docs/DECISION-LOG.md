# Decision Log

The meaningful decisions behind this system, with rationale, in one place. A PRD
deliverable. Per-experiment promote/retire calls live in `docs/experiments/`; deep
plans live in `docs/plans/`; this log is the index and the "why" of record.

Format: **Decision** · *Rationale* · pointer.

---

## Architecture

- **All-LLM controller, no hand-rolled dialog state machine.** *The agent decides next
  question / pivot / escalate in one structured LLM call per turn; "real-time
  decisioning" is the model's job, not a flowchart's. Keeps behavior improvable by prompt
  edits, which is what the recursive-improvement loop operates on.* → `ARCHITECTURE.md`,
  `docs/plans/2026-05-27-001-...`.
- **JSON envelope `{text, events, state_updates}` as the per-turn contract.** *One typed
  object carries what to say, what decisions were made (the audit log / dashboard
  decisions), and the state delta. `text` is the first field so a future streaming-voice
  consumer can split it off.* → `contracts/envelope.py`.
- **Closed schemas (`extra="forbid")` everywhere.** *Under prompt iteration, an LLM
  emitting a near-synonym field (`grade_level` vs `grade`) raises a ValidationError
  instead of silently producing untracked state.* → `contracts/state.py`.
- **Provider-agnostic via a LangChain structured-output seam.** *OpenAI default (PRD
  framework), Anthropic fallback, injected runnable so the core is testable with a fake.
  Collapsed OpenAI + LangChain + the memory home into one refactor.* → `providers/chat.py`.
- **Agent version = content hash of (prompt + KB + playbook).** *Every call is
  attributable to the exact behavior bundle that produced it; the dashboard groups KPIs by
  it. Model id + code are pinned out-of-band (SDK version + git).* → `versioning.py`.

## Harness & scoring

- **Synthetic prospects play through the *same* `ConversationRunner` as a real call.**
  *A synthetic call exercises exactly the production path — no separate test harness that
  could drift from reality.* → `harness/runner.py`.
- **Presence-based deterministic scoring for v0; LLM-judge deferred.** *Presence is
  paraphrase-robust and needs no LLM; value-correctness is a later layer. Stated as a
  limitation rather than hidden.* → `harness/scoring.py`, LIMITATIONS.md.
- **`leak_suspected` sanity flag.** *Catches a synthetic prospect that discloses its hidden
  objection on turn 1 — a realism check on the personas themselves, so we don't grade
  against dishonest leads.* → `harness/scoring.py`.

## Scope (CEO/strategy review, 2026-05-31)

- **Voice + OpenAI + LangChain in scope; cross-call memory in scope; KPI dashboard in
  scope; doc set in scope.** *These are the literal rubric centerpiece and the named
  Minimum Requirements / deliverables.* → ROADMAP.md.
- **TensorFlow conditional, gated on a stack-binding question; cloud deploy deferred; RAG
  deferred.** *Lowest rubric value vs. effort; "web for demo" is satisfied locally; KB too
  small for RAG.* → ROADMAP.md, LIMITATIONS.md, TODOS.md.

## Voice (U5)

- **Cascade STT→LLM→TTS, not speech-to-speech.** *Reuses the unchanged text agent behind
  an audio I/O adapter; the agent the harness scores is byte-identically the one a human
  talks to.* → `docs/plans/2026-05-31-002-...`, `voice/driver.py`.
- **Terminal turns play uninterruptible; non-terminal turns allow barge-in.** *The booking
  confirmation must always be fully heard; mid-discovery the prospect can cut in.*
- **WebSocket + client-side VAD for the demo; WebRTC kept behind the transport seam.**
  *Trivial on localhost; WebRTC swap is deferred to hosted/production.* → TODOS P2.
- **Latency masked as character, not eliminated.** *~2–4s LLM-bound per turn; a "thinking"
  indicator buys it. The streaming-first-sentence hybrid is deferred to avoid spoken-vs-
  recorded drift.* → TODOS P2.

## Recursive-improvement loop (Experiment 001, 2026-05-31)

- **PROMOTE the sales-methodology playbook.** *Pure behavioral methodology, no fabricated
  facts; moved discovery-completeness 4/7 → 6/7 and contributed to the booked win.*
- **HOLD the trial-structure KB fix pending business confirmation.** *It works (variant D
  proves it) but asserts an invented "free trial" policy; promotion is blocked on Nerdy
  confirming the real one.* → `docs/experiments/2026-05-31-001-...`, RECURSIVE-IMPROVEMENT.md.

## Cross-call memory (this build)

- **Carry discovery + framing flags + a transcript window; never carry `booked`/
  `escalated`.** *Returning leads skip already-answered discovery (the existing
  skip-when-known behavior runs off seeded `state`) and get conversational continuity;
  terminal outcomes are per-call.* → `sales_agent/memory.py`.
- **File-per-lead JSON store, corrupt-file-tolerant.** *Demo-grade backing with no new
  infra; a bad file degrades to "first-time lead" rather than failing the call. LangChain-
  memory swap is the upgrade path.* → LIMITATIONS.md.
- **`lead_id` / `prior_call_count` added to `result.json` only when present.** *Keeps the
  byte-for-byte artifact contract intact for anonymous calls while letting the dashboard
  flag returning leads.* → `sales_agent/artifacts.py`.

## Dashboard (this build)

- **Read `runs/*/result.json` live; no separate datastore.** *Single source of truth is
  the artifact every call already writes; refresh after a harness batch shows new numbers.*
- **Prefer the harness `scores` block, fall back to `final_state`.** *Scored harness calls
  use ground-truth-aware scoring; un-scored CLI/voice calls still get sensible KPIs.*
- **React via CDN, no build step.** *Matches the voice demo's zero-dependency front-end;
  satisfies the React/JS stack without a toolchain.* → `dashboard/web/README.md`.
