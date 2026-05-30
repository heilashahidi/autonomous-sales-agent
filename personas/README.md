# Persona Library

Hand-crafted synthetic prospects the evaluation harness runs the sales agent
against. Each file is one persona; the filename stem is the persona `id` used by
`harness run --persona <id>`.

These are **realistic, not adversarial** (origin Scope Boundaries). The goal is
believable inbound prospects with a hidden objection and a true need beneath the
stated request — not red-team attacks on the agent.

## Schema

Each persona is a JSON object validated by `harness.persona.Persona`
(closed schema — unknown keys raise an error):

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Stable identifier; must match the filename stem |
| `archetype` | string | Short label for library coverage (e.g. `price-pushy`) |
| `discovery` | object | The five ground-truth discovery facts the prospect gives when asked: `subject`, `grade`, `urgency`, `budget_hint`, `schedule` (all required strings) |
| `hidden_objection` | string | Exactly one concern the prospect will not volunteer until the agent surfaces it |
| `true_need` | string | Exactly one real driver beneath the stated request |
| `reveal_rules` | string[] | Natural-language rules the prospect LLM follows: what to volunteer, what to withhold, and any call-ending trigger. Must be non-empty |
| `max_turns` | int? | Optional per-persona turn cap; falls back to the harness default (40) |
| `notes` | string? | Author notes; not used at runtime |

### Reveal-rule conventions

- Always include a rule that **forbids disclosing the hidden objection or true
  need in the first message**. The harness flags a first-turn disclosure as a
  realism leak.
- To make a persona end the call on a disqualifier (the AE1 shape), include a
  rule containing a phrase like "end the call if ...". The prospect LLM maps
  this to `end_call`, which the runner treats as `prospect_ended`.

## Current library

| id | archetype | subject | urgency | budget | objection theme |
|---|---|---|---|---|---|
| `test_prep_crunch` | test-prep urgency | test_prep | this_month | flexible | stigma / confidence |
| `learning_difference_reading` | learning-difference parent | reading | next_semester | cost-sensitive | prior bad tutor |
| `summer_enrichment_science` | summer enrichment | science | summer | high | online-format fit |
| `college_admissions_writing` | college admissions | writing | this_week | high | academic integrity |
| `price_pushy_algebra` | price-pushy | math | this_week | very sensitive | overpriced vs app (ends call on payment-before-trial) |
| `exploring_spanish` | early-stage explorer | foreign_language | just_exploring | unknown | commitment doubt |
| `struggling_chemistry` | grades-dropping urgency | chemistry | this_month | moderate | despair about recoverability |

## Running

```bash
# List personas
harness list-personas

# Run one synthetic call (text mode)
harness run --persona test_prep_crunch --output-dir runs/
```

Each run writes a timestamped directory under `--output-dir` containing
`transcript.jsonl`, `result.json` (agent state + the deterministic scorecard),
and `version.txt`. The scorecard records, per call: which discovery fields the
agent captured, whether it surfaced the hidden objection, whether it reframed
toward the true need, and whether the prospect booked.
