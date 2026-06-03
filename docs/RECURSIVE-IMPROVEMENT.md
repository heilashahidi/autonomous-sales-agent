# Recursive Improvement — Description

How the improvement loop works, end to end, and where the run evidence lives. A PRD
deliverable. The worked before/after is Experiment 001
(`docs/experiments/2026-05-31-001-sales-tactics-and-trial-kb.md`); this document
describes the *mechanism* that experiment is one instance of.

## The loop

```
  baseline ──▶ variant ──▶ controlled experiment ──▶ decision ──▶ promote / retire
     ▲          (edit a       (same N personas         (KPI delta,        │
     │         prompt / KB /   through the same         mechanism      ───┘
     └───────── playbook)      ConversationRunner)      traced)
```

1. **Baseline.** Run the honest synthetic personas (`personas/`) through the harness;
   capture per-call `result.json` with the deterministic scorecard. Every call is tagged
   with the **agent version** = content hash of (system prompt + KB + playbook), so the
   baseline is a named, re-identifiable bundle.

2. **Variant generation.** Change exactly one or two content files (a question's phrasing,
   an objection rebuttal, a sequencing rule, the playbook). The hash changes; the code does
   not. This is the "pick a single dimension to prove the pattern" the PRD asks for.

3. **Controlled experiment.** Run the *same* personas through the *same* runner on the
   variant. Because synthetic and live calls share `ConversationRunner`, the experiment
   exercises the production path, not a test double.

4. **Decision.** Compare KPI deltas (the dashboard's per-version view), then **trace the
   mechanism per persona** before trusting the aggregate. Promote, retire, or hold.

5. **Promote / retire.** A promoted change ships as a new shipped version (folded into the
   hash); a held change is documented with its gate. The loop repeats from the new baseline.

## What makes it *meaningful* (not flattering)

- **Honest prospects.** The personas hesitate, push back on price, and self-disqualify, so
  a KPI move is earned (RESEARCH-NOTES.md). The baseline books 4/7, not 7/7.
- **A counterweight metric.** Escalation rate is tracked beside booked rate so the loop
  can't "win" by escalating everything.
- **Mechanism over headline.** A delta is only acted on once each persona's flip is
  explained — the dashboard surfaces every decision (next question / pivot / escalate /
  book) per call for exactly this.

## The worked instance (Experiment 001)

| KPI | A baseline | D (playbook + trial-KB) |
|---|---|---|
| Booked | 4/7 | **5/7** |
| Escalated | 3/7 | **2/7** |
| Discovery-complete | 4/7 | **6/7** |

**Decision:** PROMOTE the sales-methodology playbook (pure behavioral change, moved
discovery completeness, no invented facts). HOLD the trial-structure KB fix — it works but
asserts an invented trial policy, so it is gated on Nerdy confirming the real one.

**Central finding:** the two levers **compound**. Each alone left booked rate flat at 4/7;
only together did they reach 5/7. A loop that evaluated changes in isolation would have
retired both — the reason the loop tests combinations and traces mechanism, not just
single-lever headline deltas.

## Reproduce

```bash
# Baseline, then a variant, then read the per-version comparison in the dashboard:
for p in $(harness list-personas | cut -f1); do harness run --persona "$p" --output-dir runs/; done
# edit a prompt/KB/playbook file (new version hash), re-run, then:
uvicorn dashboard.server:app --port 8050    # "By agent version (recursive-improvement view)"
```

## Honesty caveat (carried forward)

All of the above is **n=1 per persona**. The booked +1 is directionally consistent and
mechanistically explained, but not statistically established given the run-to-run
volatility in FAILURE-MODES.md §1.3. Multi-trial-per-cell with confidence intervals is the
next investment before fine-grained promote/retire calls on small deltas (TODOS P3).
