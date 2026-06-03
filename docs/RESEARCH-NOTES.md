# Research Notes

The investigation behind the design choices. A PRD deliverable. Less formal than the
decision log — this is the "what we tried to understand and what we found" record.

## Synthetic prospect design — honest, not obedient

The PRD is explicit that a weak submission *"spins up a swarm of obedient synthetic leads
who always agree."* The personas in `personas/` are designed to do the opposite:

- Each persona carries a **hidden objection** and a **true need** beneath its stated
  request, disclosed only if the agent earns it — not volunteered on turn 1 (the
  `leak_suspected` flag polices this).
- Personas are built to **hesitate, push back on price, and self-disqualify**:
  `price_pushy_algebra` refuses to close without concrete pricing; `learning_difference_
  reading` legitimately needs a specialist; `college_admissions_writing` sits at the edge
  of KB subject coverage.
- This is why the baseline books only 4/7 and the hardest personas resist every variant
  (FAILURE-MODES.md §1.2). A persona set that booked 7/7 would be the failure the PRD warns
  against.

**Open thread:** personas are hand-crafted from K-12 tutoring domain knowledge. The
PII-substituted transcript corpus the PRD mentions has not been received; once it is, the
research step is to fit persona objection/need distributions to the real corpus rather
than to intuition (LIMITATIONS.md).

## KPI selection — why these five

We track booked rate, escalation rate, discovery completeness, objection-surfaced rate,
and true-need-reframe rate. Reasoning:

- **Booked rate** is the headline sales KPI but, alone, is *gameable* and noisy at n=1.
- **Escalation rate** is its honest counterweight — an agent can inflate "not-lost" by
  escalating everything; tracking both prevents that.
- **Discovery completeness** is the leading indicator: Experiment 001 showed the playbook
  moved *this* (4/7 → 6/7) before/without moving booked rate. It is the KPI that responds
  first and most legibly to a prompt change — the best target for a tight loop.
- **Objection-surfaced / true-need-reframed** measure *consultative* behavior (did the
  agent sell, or read a script), which is the qualitative bar the PRD's "actually sells"
  language sets.

## What Experiment 001 taught about the loop

- **Improvements compound; they can look null in isolation.** The trial-KB fix and the
  playbook each left booked rate flat (4/7); only together did they reach 5/7 and drop
  escalations to 2/7. A loop that judged each change alone would have retired both.
  → this is the central finding; see RECURSIVE-IMPROVEMENT.md.
- **Pick a metric the lever actually targets.** The playbook's explicit rule was "capture
  the budget signal before closing"; discovery completeness (not booked rate) was the
  metric that moved cleanly. Choosing the proximal metric makes the loop legible.
- **Trace per-persona, not just per-aggregate.** The aggregate booked +1 only became
  trustworthy once each persona's flip was mechanistically explained (pricing rule for
  `price_pushy`, KB-gap recovery for `summer_enrichment`). The dashboard's per-call
  decision view exists for exactly this tracing.

## Methodology grounding

The agent is grounded in a consultative sales playbook
(`src/sales_agent/playbook/sales_methodology.md`), internalized as behavioral principles
rather than a rigid script — tie the close to value, capture the budget signal early,
reframe the stated request toward the true need, escalate honestly on pricing
concessions and accommodation needs. The playbook is folded into the version hash so its
effect is measurable as a distinct agent version.

## Latency research (voice)

Per-turn latency is LLM-bound at ~2–4s because the structured envelope (`text` is a
tool-call argument) buffers fully before TTS can start. Two findings shaped the U5
design: (1) a "thinking" indicator reframes the wait as advisor character and tested as
acceptable in demo; (2) a streaming-first-sentence hybrid would cut perceived latency but
doubles LLM calls and reintroduces spoken-vs-recorded drift — the exact failure the
cascade design avoided — so it is deferred (TODOS P2, DECISION-LOG).
