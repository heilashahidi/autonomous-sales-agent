# Failure-Mode Report

Where this agent breaks, why, how the system contains it, and what is still open.
A PRD deliverable. Grounded in the synthetic-prospect harness runs (Experiment 001,
`docs/experiments/2026-05-31-001-...`), the run artifacts under `runs/`, and the code's
own error paths — not in a swarm of agreeable leads.

The PRD's headline failure mode is *"a script reader with a voice that fails when
trialed by a real human."* The harness exists to provoke the failures below before a
human ever does.

---

## 1. Conversation / sales failures

### 1.1 Escalation is multi-causal — a single fix never moves the rate
**Observed:** In Experiment 001 the baseline escalated 3 of 7 personas, each for a
*different* root cause (subject-coverage rule, learning-difference rule, pricing
concession). Fixing one (pricing, in variant D) left the other two untouched.
**Impact:** Headline escalation rate looks sticky even when real progress is made on a
sub-population. **Containment:** Every `escalate` event carries a required `reason`
(`contracts/events.py`), and the dashboard breaks escalations out per agent version, so
a flat top-line rate can be decomposed into its causes. **Open:** No automated
clustering of escalation reasons yet — it is a manual read of the audit log.

### 1.2 `learning_difference_reading` never books, in any variant
**Observed:** This persona trips the explicit "escalate on learning differences /
accommodation needs" KB rule and escalates in all four experiment variants.
**Impact:** A whole prospect class is un-closeable by design. **Containment:** This is a
*deliberate* specialist-handoff lever, not a bug — but it caps the achievable booked
rate, and any "win-rate" claim that ignores it is flattering. **Open:** A specialist-match
booking path (vs. raw escalation) is out of scope for v0.

### 1.3 Run-to-run volatility on borderline personas
**Observed:** `college_admissions_writing` flip-flopped e/e/✓/e across variants;
`learning_difference` discovery completeness swung 5→3→5 on identical-intent runs.
**Impact:** At n=1 per persona, a small true effect is indistinguishable from LLM
nondeterminism. The Experiment 001 "booked +1" is directionally real and
mechanistically explained, but not statistically established. **Containment:** Decisions
log the caveat and gate promotion on it. **Open:** Multi-trial-per-cell with confidence
intervals (TODOS P3) is required before fine-grained promote/retire calls.

### 1.4 Discovery gaps concentrate in one field
**Observed:** Every incomplete baseline call missed exactly `budget_hint`. The playbook's
"always capture the budget signal before you close" principle moved discovery
completeness 4/7 → 6/7. **Impact:** A systematic blind spot, not random noise — and
exactly the kind a script reader exhibits. **Containment:** Presence-based scoring
surfaces per-field capture; the dashboard shows discovery-complete rate per version.

### 1.5 KB-gap escalations masquerade as behavior regressions
**Observed:** `summer_enrichment_science` regressed under the playbook-only variant —
it hit a trial-cost KB gap and escalated ("trial cost not confirmed") — then recovered
once the gap was closed. The playbook was never the cause. **Impact:** Easy to
misattribute a KB hole to a prompt change. **Containment:** Grounded-answer discipline
(the agent escalates rather than inventing a fact) is what made this *visible* instead
of a hallucinated price. That is the intended trade.

---

## 2. Grounding / honesty failures

### 2.1 Self-reported framing flags can over-claim
**Observed by design:** `objection_surfaced` and `true_need_reframed` are read from the
agent's own `state_updates`, not verified against ground truth. A model that *says* it
reframed gets credit. **Containment:** The harness records the transcript alongside the
flag so a human (or the deferred LLM-judge layer) can cross-check; the `leak_suspected`
sanity flag catches a prospect that disclosed its hidden objection on turn 1.
**Open:** The LLM-judge value-correctness layer is not built — v0 scoring is presence-based.

### 2.2 Invented-fact risk is fenced, not eliminated
**Observed:** The trial-structure KB fix that lifts booked rate asserts a "free 45-min
trial" policy invented for the experiment. **Containment:** It is marked
`[CONFIRM WITH HUMAN]` and held out of the shipped agent (DECISION-LOG). The agent
escalates on unconfirmed pricing rather than fabricating. **Open:** Promotion is blocked
on Nerdy confirming the real policy.

---

## 3. Runtime / system failures

### 3.1 Structured-output generation can fail
**Path:** `run_turn` retries schema-invalid or empty envelopes twice, then raises
`EnvelopeGenerationError`; the runner converts it to an `agent_error` termination and
still writes artifacts. **Observed:** 1 `agent_error` in the current `runs/` corpus.
**Impact:** A failed call produces a partial, inspectable artifact instead of a crash or
a silently dropped call.

### 3.2 Provider/network errors are terminal but contained
**Path:** Any exception from the chat model is wrapped as `EnvelopeGenerationError` →
`agent_error` (no raw traceback to the operator, artifacts still written). A chat-model
timeout bounds a hung provider call.

### 3.3 Voice: single-session, non-cancellable mid-LLM
**Path:** The voice demo is single-session; a driver thread blocked in `model.invoke()`
cannot be cancelled if the prospect hangs up mid-turn — it drains when the HTTP call
returns. **Impact:** Fine for one session; a thread/connection leak under real volume.
**Containment:** `--max-instances 1` on deploy + a chat-model timeout. **Open:** Async
LLM calls / session pool before multi-user hosting (TODOS P2).

### 3.4 Voice: STT mishears and latency
**Observed during U5 bring-up:** STT hallucination on silence and echo were real enough
to need an echo guard, English STT pinning, and a sticky pause (commits `7ad2f1f`,
`2f21dc6`). Per-turn latency is LLM-bound at ~2–4s because the structured envelope
buffers fully before TTS. **Containment:** A "thinking" indicator masks latency as
character; terminal turns play uninterruptible so the booking confirmation is always
heard. **Open:** The `stream-first-sentence` latency hybrid (TODOS P2).

### 3.5 Cross-call memory is best-effort, not transactional
**Path:** A corrupt per-lead memory file is ignored (logged, treated as a first-time
lead) rather than failing the call; `booked`/`escalated` deliberately never carry
across calls. **Impact:** A returning lead with an unreadable file is silently treated
as new — safe, but the carry-over is lost. **Open:** No locking for concurrent calls to
the same lead; the file-per-lead store is a demo-grade backing for the LangChain-memory
swap noted in TODOS.

---

## How to reproduce these

Run the harness against the honest personas and read the artifacts in the dashboard:

```bash
for p in $(harness list-personas | cut -f1); do harness run --persona "$p" --output-dir runs/; done
uvicorn dashboard.server:app --port 8050   # escalation reasons + per-version rates
```

The personas in `personas/` are written to hesitate, push back on price, and
disqualify themselves — see RESEARCH-NOTES.md for the design rationale.
