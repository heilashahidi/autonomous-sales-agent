---
date: 2026-05-27
topic: synthetic-prospect-harness
---

# Synthetic Prospect & Evaluation Harness (v0)

## Summary

A dev-scaffolding harness that runs the sales agent against hand-crafted synthetic prospects in a text-first, two-LLM loop, producing a transcript and a row of deterministic ground-truth checks per call. Voice runs through the same loop for milestone-only sanity checks. This is the atomic unit on which the strategy doc's "compounding improvement" track later builds A/B experiments, LLM-judge scoring, and human-floor comparisons.

---

## Problem Frame

The Nerdy autonomous sales agent has no one to talk to during development. Real inbound calls are not available for iteration, and a single developer running ad-hoc test conversations cannot reproduce the same scenario twice, cannot tell whether an agent change *helped* or just landed in a different conversation, and cannot run enough calls to detect a real KPI move. The PRD specifically warns about the "swarm of obedient synthetic leads who always agree" failure mode — synthetic prospects that are either too easy (the agent looks better than it is) or too unbounded (every run is a different test) produce no signal.

Without a harness, the recursive-improvement loop the PRD demands cannot be demonstrated, and the strategy doc's "compounding improvement" bet has no engine.

---

## Actors

- A1. **Developer**: invokes the harness from the command line, inspects transcripts and result files, makes changes to the agent or persona library, re-runs.
- A2. **Sales agent (system under test)**: the autonomous AI agent being scaffolded. Consumes turns of prospect text and emits agent text plus structured events (discovery captured, escalation, book/no-book).
- A3. **Prospect LLM (synthetic prospect)**: an LLM instance prompted with one persona's hidden profile and reveal rules; plays the prospect for one call.
- A4. **Persona library**: the hand-crafted set of 5–10 JSON profiles checked into the repo. The library defines the ground truth a call is scored against.

---

## Key Flows

- F1. **Single synthetic call**
  - **Trigger:** Developer runs `harness run --persona <id> --agent-version <tag>` (exact CLI shape decided in planning).
  - **Actors:** A1, A2, A3, A4.
  - **Steps:**
    1. Harness loads persona profile from A4.
    2. Harness instantiates A3 with the profile as hidden context plus reveal rules.
    3. Harness instantiates A2 at the specified agent version.
    4. Two-LLM loop: A2 speaks first (greeting), A3 responds, alternating until a termination condition fires.
    5. Harness captures every turn to a transcript and every agent structured event to a result record.
    6. After termination, harness scores the result deterministically against the persona's ground-truth profile.
  - **Outcome:** A timestamped run directory exists on disk containing the transcript, the result record (deterministic booleans), the persona ID, and the agent version tag.
  - **Covered by:** R1, R2, R3, R4, R5, R6, R8, R9, R10.

- F2. **Milestone voice check**
  - **Trigger:** Developer runs the same harness command in voice mode before a checkpoint.
  - **Actors:** A1, A2, A3.
  - **Steps:** Same as F1 but with TTS on prospect output and STT on agent input. The agent runs through its real voice path.
  - **Outcome:** Same artifact set as F1, plus the audio. Used to spot voice-specific regressions (STT errors on tutoring-domain vocabulary, barge-in handling, latency).
  - **Covered by:** R7.

---

## Requirements

**Persona library**

- R1. The harness reads persona profiles from a versioned location in the repo (hand-crafted, not generated in v0).
- R2. Each profile contains: discovery fields (subject, grade level, urgency, budget hint, schedule constraint), exactly one hidden objection, exactly one true need beneath the stated need, and reveal rules that define when the prospect volunteers vs. withholds information.
- R3. The v0 library contains between 5 and 10 personas covering varied combinations of (urgency × budget × objection-type × subject).

**Call execution**

- R4. The harness runs the sales agent and the prospect LLM in a two-LLM loop, alternating turns, with the prospect LLM seeded by exactly one persona profile per call.
- R5. The default modality is text. A voice mode exists and runs the same loop through the agent's real TTS/STT path (for milestone-only use, not per-call iteration).
- R6. A call ends when one of: the agent emits a "book trial" event, the agent emits an "escalate to human" event, the prospect ends the call per reveal rules (e.g., disqualifier triggered), or a maximum-turn cap is reached.
- R7. Voice mode produces the same artifact set as text mode plus audio output.

**Output and scoring**

- R8. Each call produces a transcript artifact recording every turn with speaker, text, and turn index.
- R9. Each call produces a result artifact recording deterministic booleans against the ground-truth profile: did the agent capture each discovery field, did the agent surface the hidden objection, did the agent reframe toward the true need, did the prospect book.
- R10. Each call's output set is tagged with the agent version (so future variant comparison can attribute results to a specific agent version) and the persona ID.

**Reproducibility**

- R11. Calls are addressable by a stable run identifier; re-running the same persona against the same agent version produces a new run, never overwrites the previous one.

---

## Acceptance Examples

- AE1. **Covers R6.** Given an agent that asks for credit card information before offering a trial and a persona whose reveal rules include "ends the call if asked for payment before a trial is offered," when the call runs, the prospect ends the call within one turn of the payment request and the result records `booked = false`.
- AE2. **Covers R9.** Given a persona whose hidden objection is "worried tutoring signals my kid is failing" and an agent that completes discovery but never asks an emotional or framing question, when the call ends, `objection_surfaced = false` even if `booked = true`.
- AE3. **Covers R10, R11.** Given two runs against the same persona at agent versions `v0.1.0` and `v0.1.1`, when both calls complete, two distinct run directories exist on disk, each tagged with its agent version, and neither has overwritten the other.

---

## Success Criteria

- A developer can run the harness against any persona at any agent version and, within a minute or so, inspect both a readable transcript and a row of binary "did the agent do its job" booleans. The handoff to ce-plan is concrete enough that planning does not need to invent the artifact shape, the call lifecycle, or the persona schema.
- The harness exposes the agent's behavior in a way that makes obvious failures visible (e.g., agent skipped discovery entirely; agent never surfaced a known objection). The output is debuggable without reading code.
- The resulting artifacts are shaped so that the future layers named in Scope Boundaries (A/B comparison, LLM-judge scoring, matched-segment comparison, persona auto-generation) can be added by reading and aggregating across runs, not by re-architecting v0.

---

## Scope Boundaries

- A/B experiment / variant-promotion framework — belongs to the "Experiment & promotion loop" track in `STRATEGY.md`, not this harness.
- LLM-as-judge qualitative scoring — added as a later layer on top of v0's deterministic checks.
- Human-floor matched-segment comparison — needs Nerdy's real call data, deferred until that integration exists.
- Adversarial / red-team persona generation — a separate evaluation surface; v0 personas are realistic, not deliberately adversarial.
- Persona auto-generation (LLM-sampled or corpus-derived) — v0 is hand-crafted only.
- Integration with Nerdy's PII-substituted transcript corpus.
- Cross-call memory / multi-call prospect persistence.
- Statistical-significance tooling and confidence intervals.
- Real-human red-team rubric scoring (a metric in `STRATEGY.md`, but its scoring path is separate from this harness).

---

## Key Decisions

- **Dev scaffolding is the primary job of v0, not red-teaming or experiment-engine.** Rationale: the agent doesn't exist yet; the first job of the harness is to give the agent someone to talk to and the developer a deterministic way to inspect what happened. Red-team and experiment uses are downstream once the agent is real.
- **Hybrid prospect form (structured profile + LLM voice) over either pure static profiles or pure free-form LLM personas.** Rationale: the structured profile gives reproducible ground truth to score against; the LLM voice gives a conversation that doesn't feel like a fixture.
- **Text-first with voice for milestones only.** Rationale: voice cost (TTS + STT + latency) per call makes running hundreds of comparison calls infeasible. Text iteration preserves the economics of the downstream improvement loop while voice is preserved for milestone fidelity checks against the real audio path.
- **Profile schema = discovery + one hidden objection + one true need.** Rationale: minimum schema that lets the harness score for both *completeness* (discovery) and *depth* (did the agent surface what the prospect wouldn't volunteer). Fuller schemas (willingness-to-pay ceiling, full disqualifier list) are deferred.
- **Deterministic ground-truth checks over LLM-judge scoring in v0.** Rationale: binary "did the agent capture subject?" is enough to prove the harness atom; LLM-judge adds a qualitative dimension later without requiring v0 to rewrite scoring.
- **5–10 hand-crafted personas, not generated.** Rationale: personas you understand can be debugged; personas you generate first compound your unknowns. Auto-generation is a later track.
- **Sequence: shape the agent first, then return to this harness.** Rationale: the harness depends on a turn-by-turn agent contract that doesn't exist yet. Defining that contract inside the harness brainstorm would lock the agent into a shape chosen before the agent's own brainstorm has tested it. The harness requirements above remain valid; planning is held until the agent brainstorm has named the contract.

---

## Dependencies / Assumptions

- **The sales agent exposes a turn-by-turn text interface that the harness can drive.** Without this contract, the harness cannot run. Confirming or shaping that interface is the cross-cutting dependency called out at synthesis time.
- **An LLM provider with reasonable latency and per-token cost is available** for playing the prospect role; specific provider choice is a planning decision.
- **A TTS/STT path exists or will exist on the agent side** for milestone voice runs. The harness reuses the agent's real voice path rather than building its own.
- **Personas can be hand-authored by the developer in reasonable time.** A persona with a 3-field profile + reveal rules is assumed to take roughly an hour of authoring; ten personas is a weekend-scale investment, consistent with the v0 ship plan agreed in brainstorm.

---

## Outstanding Questions

### Deferred to Planning

- [Affects R2][Technical] What is the exact prompt structure used to keep the prospect LLM from leaking the full hidden profile in turn 1? v0 should include at least a sanity check that the prospect didn't volunteer the objection or true need without being asked — but the prompting strategy itself is a planning detail.
- [Affects R10][Technical] How is "agent version" identified — git SHA, semver tag, content hash of the agent's prompt and config bundle? Needs to integrate with whatever versioning the agent track adopts.
- [Affects R6][Technical] What is the maximum-turn cap, and is it persona-configurable? Reasonable default, refined empirically.
- [Affects R8, R9][Technical] Exact artifact format (JSONL vs. JSON, directory layout, file naming) — implementation detail belonging to the planner.
- [Affects R3][Needs research] What are realistic Nerdy prospect archetypes the hand-crafted set should cover (e.g., test-prep urgency, learning-difference parents, summer enrichment, college admissions)? Worth a brief look at the PII-substituted corpus when it lands, even though full corpus integration is deferred.
