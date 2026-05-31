---
name: Nerdy Autonomous Sales Agent
last_updated: 2026-05-31
---

# Nerdy Autonomous Sales Agent Strategy

> **PRD anchor.** This project is graded against `PRD - Nerdy.md`. The scored
> rubric ("What We Are Evaluating") is: a **voice agent that actually sells**,
> **honest synthetic prospects**, and a **loop that moves a meaningful KPI**.
> Pillars 2 and 3 are done (harness + improvement loop with before/after
> evidence). The remaining work is the voice delivery layer, observability
> dashboard, cross-call memory, and the doc set. The full PRD-coverage map,
> scope decisions, and build sequence live in `docs/ROADMAP.md`.

## Target problem

Parents and students researching tutoring call in at odd hours with half-formed needs (subject, urgency, budget). They either reach voicemail, get a junior rep who can't qualify well, or hang up before a human is available — so high-intent leads cool off before anyone reaches them.

## Our approach

Win by being always-on with consistent qualification quality, then compound that advantage through controlled experiments and self-play — so 24/7 coverage outperforms the human floor over time instead of just being a cheaper version of it.

## Who it's for

**Primary:** Nerdy sales ops / growth leaders — they're hiring this product to run their inbound sales floor 24/7 with measurable, improvable tactics, so they can attribute wins to specific choices (script, sequencing, objection handling) instead of "which rep was on shift."

## Key metrics

- **Booked-rate per call** — % of inbound calls resulting in a booked trial/consultation, measured head-to-head against the human floor on matched lead segments. Outcome / lagging.
- **Qualification completeness** — % of required discovery fields (subject, grade, urgency, budget signal) captured per call. Process / leading.
- **Real-human red-team score** — qualitative 1–5 rubric from a weekly batch of calls reviewed by a senior human rep. Guards against synthetic-prospect overfitting.
- **Variant promotion velocity** — # of A/B-tested tactic changes promoted per week from the recursive improvement loop. Measures whether compounding is actually compounding.

## Tracks

### Voice agent core

The conversation engine: real-time STT/TTS, low-latency turn-taking, consistent persona, knowledge-grounded answers, and in-call decisioning (next question / pivot to close / escalate).

_Why it serves the approach:_ without a consistently competent agent, "always-on" is just a worse human floor.

### Synthetic prospect & evaluation harness

Generation of believable adversarial prospects (hesitant, price-pushy, self-disqualifying), plus the red-team rubric and matched-segment comparisons against the human floor.

_Why it serves the approach:_ honest evaluation is the engine that makes "compounding improvement" real instead of a vanity loop.

### Experiment & promotion loop

A/B variant generation on scripts, sequencing, and rebuttals; controlled experimentation; promote-or-retire decisioning; decision log.

_Why it serves the approach:_ this is the literal mechanism by which the agent compounds week over week.

### Observability & attribution

Full transcripts, per-call version tagging, dashboards for the four key metrics, and drill-down from a moving KPI to the variant that caused it.

_Why it serves the approach:_ if you can't attribute a KPI movement to a specific tactic, neither always-on nor compounding has any feedback loop to ride.
