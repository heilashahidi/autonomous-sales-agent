---
date: 2026-05-27
topic: sales-agent-v0
---

# Sales Agent v0 — Decisioning Surface and Turn Contract

## Summary

A v0 sales agent for Nerdy K-12 inbound tutoring calls, built as an all-LLM controller. Every turn the LLM receives the transcript + agent-owned state + retrieved KB chunks + a single system prompt, and emits a JSON envelope `{text, events[], state_updates}`. The state envelope is the explicit contract the synthetic-prospect harness scores against; resolving this brainstorm unblocks `docs/brainstorms/synthetic-prospect-harness-requirements.md`.

---

## Problem Frame

The PRD requires an agent that can run a discovery-to-close conversation autonomously and make three real-time decisions per turn: what to ask next, when to pivot toward close, and when to escalate. The synthetic-prospect harness has already been scoped, but it cannot be planned or built until the agent it talks to has a defined turn-by-turn contract — there is no surface to dial against.

The decisioning architecture is also load-bearing for the strategy doc's "compounding improvement" track. Whatever shape decisions take in v0 becomes the unit of experimentation: prompt-versioning, FSM-rule editing, policy-file edits, or tool-implementation swaps each create very different experiment loops. Picking the wrong shape here costs more than picking the wrong wording in any individual prompt.

---

## Actors

- A1. **Developer**: writes the system prompt, KB chunks, and agent versioning; iterates by editing prompt + KB and re-running through the harness.
- A2. **Sales agent v0 (system under design)**: the LLM-driven controller. Receives turn input, emits a JSON envelope per turn.
- A3. **Synthetic prospect (via harness)**: the LLM-played persona on the other end of every dev call. Defined fully in the harness requirements doc; the agent does not know it is synthetic.
- A4. **KB**: the small set of grounded chunks (pricing, what Nerdy is, top-3 objection rebuttals). v0 is hand-authored and version-controlled in the repo.
- A5. **Retrieval step**: an upstream component that selects the relevant KB chunks for the agent's prompt each turn. Conceptually separate from the LLM call; whether it lives in harness code, agent code, or a shared module is a planning decision.

---

## Key Flows

- F1. **One agent turn**
  - **Trigger:** Caller (synthetic prospect in dev, real prospect in production) has just spoken.
  - **Actors:** A2, A4, A5.
  - **Steps:**
    1. Retrieval step (A5) selects relevant KB chunks (A4) given the latest prospect turn and recent transcript.
    2. Agent's input is assembled: system prompt + transcript context + current state + retrieved chunks.
    3. LLM call produces the JSON envelope: `text` (what the agent says), `events[]` (audit-log entries for this turn), `state_updates` (cumulative knowledge updates).
    4. Caller hears (or, in dev, receives as text) the `text`. Harness merges `state_updates` into the persisted state and appends `events` to the audit log.
  - **Outcome:** Conversation advances by one agent turn; harness's state object reflects everything the agent now knows; audit log captures what happened this turn.
  - **Covered by:** R1, R2, R3, R5, R6, R7, R8.

- F2. **Discovery-to-close call (end-to-end)**
  - **Trigger:** New call begins.
  - **Actors:** A2, A3, A4, A5.
  - **Steps:**
    1. Agent emits greeting (turn 0 — no prospect input yet).
    2. F1 repeats turn-by-turn until a termination event fires.
    3. Termination conditions: agent emits `book_trial`, agent emits `escalate(reason)`, prospect ends call per their reveal rules, or the harness's max-turn cap is hit.
  - **Outcome:** A complete transcript and a final state object exist on disk, taggable by agent version.
  - **Covered by:** R10, R11, R12.

- F3. **Escalation**
  - **Trigger:** During F1, the agent's prompt rules trigger (discount requested, refund/cancellation requested, complaint, agent doesn't know the answer).
  - **Actors:** A2.
  - **Steps:**
    1. Agent emits `escalate(reason)` event in its envelope for the turn.
    2. Agent's `text` for the same turn says something like "Let me get someone who can help you with that" (exact wording: planning detail).
    3. Call ends after this turn.
  - **Outcome:** State records `escalated = true` with the reason; downstream review / human handoff is a separate flow not in v0 scope.
  - **Covered by:** R9.

---

## Requirements

**Turn contract**

- R1. Each agent turn produces a single JSON envelope with three top-level fields: `text` (string, the agent's utterance), `events` (array of structured audit-log entries for this turn), and `state_updates` (object, cumulative knowledge merged into persistent state by the harness).
- R2. The agent must emit the envelope in a format the harness can parse deterministically (i.e., structured outputs / JSON mode at the LLM layer; exact API choice is planning).
- R3. The envelope's `events` array uses a fixed vocabulary covering at minimum: discovery-question-asked, objection-surfaced, true-need-reframed, pivot-to-close, book-trial, escalate. The exact event names are a planning decision; the closed-set discipline is the requirement.

**State model**

- R4. Persistent state is owned by the agent's `state_updates`, merged turn-by-turn by the harness, and echoed back to the agent in the next turn's input. The agent is the only writer; the harness is the persister and reader.
- R5. State at minimum tracks every field the harness scores against in `docs/brainstorms/synthetic-prospect-harness-requirements.md` (discovery fields, objection_surfaced, true_need_reframed, booked, escalated). Additional fields may be added by the agent at no cost.

**Per-turn input**

- R6. Each turn the agent receives four components: the system prompt, transcript context, current state object, and retrieved KB chunks selected by an upstream retrieval step.
- R7. Retrieval runs every turn (not on-demand from the agent). v0 uses off-the-shelf embeddings with hand-rolled similarity; production retrieval infra is not required for v0.

**Decisioning**

- R8. The agent's three turn-level decisions — what to ask next, when to pivot to close, when to escalate — are all made by the LLM within the system prompt's rules. No FSM, policy file, or external rule engine in v0.
- R9. Escalation triggers are listed in the system prompt at minimum: discount/concession requests, refund or cancellation requests, complaints, and "I don't know the answer." When triggered, the agent emits an `escalate` event with a reason string in the same turn it acknowledges the handoff in text.

**Call lifecycle**

- R10. Calls begin with a greeting turn (no prospect input). End when any of: agent emits `book_trial`, agent emits `escalate`, prospect ends call per their reveal rules, or the harness's max-turn cap is hit.
- R11. Each call is tagged with the agent version that ran it; v0 ships with one agent version, but the tagging mechanism is in place from day one to support later A/B experiments.
- R12. No cross-call memory in v0. Every call starts with empty state.

**Knowledge**

- R13. v0 KB contains 5–10 hand-authored chunks covering Nerdy's K-12 tutoring basics: pricing/packages, what Nerdy is, top-3 most common objection rebuttals. New chunks can be added without re-architecting the agent.
- R14. Agent responses to questions answerable from the KB must ground in the retrieved chunks. The agent must not fabricate pricing, policies, or competitive claims.

**Persona and scope**

- R15. v0 is single line of business: Nerdy K-12 tutoring inbound only. The system prompt embeds the persona (consistent voice, tone, name if any).
- R16. The agent is text-in / text-out at the contract level. Voice (TTS/STT) is handled by the harness's milestone runs through the same text contract; the agent itself has no voice layer in v0.

---

## Acceptance Examples

- AE1. **Covers R3, R5, R8.** Given a prospect who has already shared subject and grade level, when the agent asks for budget on the next turn, the envelope contains a `discovery-question-asked` event with `field: budget` and `state_updates` reflecting the agent's working understanding of what it still needs. Subject and grade-level state fields remain populated from prior turns.
- AE2. **Covers R9.** Given a prospect who asks for a 20% discount on the published price, when the agent's next turn fires, the envelope contains an `escalate` event with a reason that names the discount request, and the agent's `text` acknowledges the handoff rather than offering a counter-discount.
- AE3. **Covers R14.** Given a prospect asking "do you tutor for AP Calculus?" and a KB chunk listing supported subjects that includes AP Calculus, when the agent's next turn fires, the answer matches the chunk's content. Given the same question and no KB chunk that lists subjects, the agent either escalates or asks a clarifying question — but does not invent a subject list.
- AE4. **Covers R1, R2.** Given any turn, when the agent's output is parsed by the harness, the parser succeeds without falling back to text scraping. A run where the agent emitted malformed JSON for any turn is treated as a failed run, not a salvageable one.
- AE5. **Covers R12.** Given two consecutive calls against the same persona at the same agent version, when both calls run, neither call's state object contains any data carried over from the other.

---

## Success Criteria

- The harness can run an end-to-end synthetic call against this agent and produce a transcript + state object scored against the harness's deterministic checks. The harness's "shape the agent first" outstanding question can be marked resolved by referencing this doc.
- A developer can change the agent's behavior by editing exactly one system prompt file (plus optionally KB chunks) and re-running. The "what changed between v0.1.0 and v0.1.1" diff is small and human-readable.
- Calls terminate cleanly under all four termination conditions (book, escalate, prospect-ends, max-turn cap) without manual intervention.
- The agent never invents pricing, policies, or competitive claims. When the KB cannot answer a question, the agent escalates or clarifies rather than hallucinating.

---

## Scope Boundaries

- Multi-line-of-business — only K-12 tutoring inbound in v0. Test prep, college admissions, adult learning, etc. are deferred.
- Cross-call memory / prospect persistence — every call starts fresh in v0.
- Confidence scoring + threshold-based escalation — LLM-driven escalation only.
- Topic-based auto-escalation rules (regex / classifier on prospect text) — LLM-driven only.
- Tool-use for KB lookup — RAG-prepend is the only retrieval path; no `lookup_kb()` tool.
- FSM / policy-file / external rule engine for decisioning — all-LLM controller only.
- Voice (TTS/STT) at the agent layer — the harness handles milestone voice through the agent's text contract; production voice path is a later track.
- Outbound calling — inbound only in v0.
- Multi-language support — English only in v0.
- KB authoring / management UI — KB chunks are hand-authored markdown/JSON in the repo for v0.
- Human-review-after-escalation flow — escalation produces a state field and ends the call; what happens to the escalated call afterward is out of scope.

---

## Key Decisions

- **All-LLM controller over FSM, policy-file, or tool-use loop.** Rationale: fastest iteration through prompt edits, lowest plumbing, and the v0 goal is to prove the contract end-to-end. Trade-off acknowledged: the experiment surface becomes "prompt versions" rather than "policy rules," which is coarser. The harness's deterministic state checks compensate by giving fine-grained scoring even when prompts change as a unit.
- **JSON envelope `{text, events[], state_updates}` as the per-turn output.** Rationale: explicit, parseable, deterministic. Easy to log, diff between versions, and validate with a schema. The harness's state-based scoring becomes trivial when the agent emits state updates structurally.
- **Stateful, agent owns the state.** Rationale: the harness's deterministic scoring needs structured "what does the agent know" — re-deriving that from a transcript every turn is fuzzy. State drift is *visible* through harness checks (agent mentioned budget in text but didn't update state → harness flags `budget_captured = false`), turning a failure mode into observable debug signal.
- **RAG retrieval prepended per turn over KB-stuffed system prompt or tool-use lookup.** Rationale: scales beyond v0's 5–10 chunks without adding tool-call latency or reshipping the entire KB in every prompt. Hand-rolled embedding + similarity is acceptable for v0; production retrieval is a later concern.
- **LLM-driven escalation over topic-rule auto-escalation or confidence-threshold-based escalation.** Rationale: consistent with the all-LLM-controller choice. Known failure mode: the agent may forget to escalate when it should. The hybrid topic-rules-plus-LLM pattern is the natural production upgrade; v0 catches the failures via harness scoring.
- **Single LOB, single persona, hand-authored KB in v0.** Rationale: agent surface is the bet; multi-LOB and KB-management infra are scope expansions that don't change the contract.

---

## Dependencies / Assumptions

- **The chosen LLM exposes reliable structured-output / JSON-mode.** Without this, the JSON envelope contract is fragile. Specific model choice (Claude, GPT, etc.) is a planning decision.
- **An off-the-shelf embedding model and a simple similarity step are sufficient for v0 retrieval.** No production vector DB or reranker required at the 5–10 chunk scale.
- **The harness's persona library covers enough variation to surface real agent failures.** If the v0 personas all happen to be easy, the agent will look better than it is — this risk is owned by the harness brainstorm, not this one.
- **Voice-streaming is deferred, not silently assumed solved.** The JSON envelope blocks token streaming, which is fine for text-first dev iteration and acceptable for milestone voice runs. The production voice path will eventually need a streaming-friendly contract; that work is out of scope here.

---

## Outstanding Questions

### Deferred to Planning

- [Affects R3][Technical] What is the exact closed-set vocabulary for `events[]`? The v0 set should at minimum cover the harness's deterministic-check fields plus enough audit signal to debug a failed call, but the specific list is a planning concern.
- [Affects R2][Technical] Which LLM provider and model version for v0? Choice affects JSON-mode behavior, latency, cost, and prompt-engineering ergonomics.
- [Affects R7][Technical] Which embedding model and similarity metric for v0 retrieval? At 5–10 chunks anything reasonable works, but planning should pick to avoid bikeshedding later.
- [Affects R11][Technical] How is "agent version" identified — git SHA of the prompt file, content hash of (prompt + KB) bundle, or a manual semver tag? Needs to integrate with whatever versioning the harness adopts.
- [Affects R9][Technical] Exact prompt wording for the escalation rules. The list of triggers is decided; the wording that gets the LLM to reliably follow them is a planning + iteration concern.
- [Affects R6, R13][Needs research] What's the minimum useful K-12 KB content for v0? Worth a brief look at how Nerdy currently positions K-12 packages and what the most common prospect questions are, even though full corpus integration is deferred.
- [Affects R1, R16][Technical] Voice mode currently piggybacks on the text contract via the harness's milestone runs. What's the lightest streaming-friendly variant of the contract that the production voice path will eventually need? Worth sketching during planning so v0 doesn't paint into a corner, even though no v0 code targets streaming.
