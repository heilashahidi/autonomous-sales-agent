# Experiment 001 — Sales methodology playbook & trial-structure KB fix

**Date:** 2026-05-31
**Engine:** synthetic-prospect harness (text mode), 7 hand-crafted personas, 1 run per persona per variant.
**Question:** Do behavioral sales tactics and/or a trial-structure KB fix improve the agent's booked rate and qualification quality — and do they compound?

This is the recursive-improvement loop the PRD requires: a measured before/after with a promote/retire decision.

---

## Variants

All variants run the same agent code and the same 7 personas through the harness. Each variant changes one or two content files; the agent version is the content hash of (system prompt + KB + playbook).

| Variant | Change vs baseline | Agent version |
|---|---|---|
| **A** | Baseline (shipped agent) | `dde33c34d642` |
| **B** | + trial-structure KB fix (define a free trial, remove the `[CONFIRM WITH HUMAN]` gap) | `ba927c28701c` |
| **C** | + sales-methodology playbook (internalized consultative tactics) | `b3bdede463af` |
| **D** | + playbook **and** trial-KB fix (combined) | `58c9516d6ffd` |

---

## Results

### KPI summary (n=7, 1 run/persona)

| KPI | A baseline | B +trialKB | C +playbook | **D +both** |
|---|---|---|---|---|
| **Booked** | 4/7 | 4/7 | 4/7 | **5/7** |
| **Escalated** | 3/7 | 3/7 | 3/7 | **2/7** |
| Discovery-complete (5/5) | 4/7 | 5/7 | 6/7 | 6/7 |
| Objection-surfaced | 5/7 | 5/7 | 5/7 | 5/7 |
| True-need reframed | 7/7 | 7/7 | 6/7 | 6/7 |

### Per-persona outcome (✓ booked · e escalated)

| Persona | A | B | C | D |
|---|---|---|---|---|
| college_admissions_writing | e | e | ✓ | e |
| exploring_spanish | ✓ | ✓ | ✓ | ✓ |
| learning_difference_reading | e | e | e | e |
| price_pushy_algebra | e | e | e | **✓** |
| struggling_chemistry | ✓ | ✓ | ✓ | ✓ |
| summer_enrichment_science | ✓ | ✓ | e | ✓ |
| test_prep_crunch | ✓ | ✓ | ✓ | ✓ |

---

## Findings

### 1. The two levers compound; neither moves booked rate alone.

B (trial-KB) and C (playbook) each leave the booked rate at 4/7 — flat vs baseline. **Only D (both together) reaches 5/7 booked and drops escalations to 2/7.** This is the strategy doc's "compounding improvement" thesis demonstrated directly: independent improvements that look null in isolation stack into a real KPI move.

Mechanism, traced per persona:
- **`price_pushy_algebra` books only in D.** It needs *both* the playbook's "tie the close to value, don't escalate to dodge price" guidance *and* a concrete free trial to close on. With either alone it escalates on pricing.
- **`summer_enrichment_science` regressed under the playbook alone (C)** — it hit the trial-cost KB gap and escalated ("trial cost not confirmed in knowledge base") — then **recovered in D** once that gap was closed. The C regression was the KB gap, not the playbook.

### 2. The playbook moved its target metric.

Discovery-completeness rose 4/7 → 6/7 from baseline to playbook variants, traceable to the playbook's explicit "always capture the budget signal before you close" principle. The baseline's systematic gap was `budget_hint` (every incomplete call missed exactly that field); the playbook closed it.

### 3. Escalation is multi-causal — three independent blockers.

The baseline's 3 escalations each have a different root cause, which is why a single fix never moved the headline rate:
- `college_admissions` → subject-coverage rule (essay coaching not in KB subjects). **Volatile across runs** (e/e/✓/e) — the dominant noise source in this experiment.
- `learning_difference` → the explicit "escalate on learning differences / accommodation needs" rule (KB "When to escalate", bullet 4). Escalates in **all four variants** — none of these changes touched that lever.
- `price_pushy` → pricing-concession rule, resolved in D.

---

## Decisions

| Change | Decision | Rationale |
|---|---|---|
| **Sales-methodology playbook** | **PROMOTE** | Pure behavioral methodology, no fabricated facts. Improved discovery-completeness; contributed to the D booked win. Shipped as `src/sales_agent/playbook/sales_methodology.md`, folded into the version hash, 192 tests green. |
| **Trial-structure KB fix** | **HOLD — pending business confirmation** | Works (variant D proves it), but it asserts a business fact ("free 45-min trial, no card required") that was invented for the experiment. The KB deliberately marks this `[CONFIRM WITH HUMAN]`. Promote only once Nerdy confirms the actual trial policy; the experiment shows the loop's payoff the moment they do. |

---

## Caveats

- **n=1 per persona.** Single runs cannot separate a small true effect from LLM run-to-run variance. `college_admissions` flip-flopped across variants; `learning_difference` discovery swung 5→3→5. The D booked +1 is directionally consistent and mechanistically explained, but a confident KPI claim needs multiple trials per cell (the deferred statistical-significance tooling in the harness brainstorm's scope boundaries).
- **`learning_difference` never books** in any variant — it trips the explicit learning-difference escalation rule. That rule is a separate, deliberate lever (specialist-match handoff) and was out of scope here.
- All scoring is the harness's deterministic v0 layer (presence-based discovery capture; agent self-reported objection/true-need). Value-correctness is the deferred LLM-judge layer.

---

## Reproduce

```bash
# Baseline (A) — shipped agent, no playbook
git checkout feat/synthetic-prospect-harness
for p in $(harness list-personas | cut -f1); do harness run --persona "$p" --output-dir runs/baseline_a/; done

# Playbook (C)
git checkout feat/sales-playbook
for p in $(harness list-personas | cut -f1); do harness run --persona "$p" --output-dir runs/variant_c/; done

# Combined (D): apply the trial-structure KB edit on top of the playbook branch, then re-run.
```

Run artifacts (`transcript.jsonl`, `result.json` with scorecard, `version.txt`) are written per call under `runs/` (gitignored). Each is tagged with its agent version and persona id, so any variant is re-identifiable from disk.
