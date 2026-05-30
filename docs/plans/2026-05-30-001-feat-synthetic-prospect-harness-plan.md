---
title: "feat: Synthetic Prospect & Evaluation Harness v0 (text-mode)"
type: feat
status: completed
date: 2026-05-30
origin: docs/brainstorms/synthetic-prospect-harness-requirements.md
---

# feat: Synthetic Prospect & Evaluation Harness v0 (text-mode)

## Summary

Build a dev-scaffolding harness that runs the shipped sales agent against hand-crafted synthetic prospects in a text-first, two-LLM loop, producing a transcript plus a row of deterministic ground-truth booleans per call. A new sibling package `src/harness/` drives the agent through its already-shipped `ConversationRunner` / `ProspectCallback` seam: a prospect LLM (mirroring the agent's forced-tool-use pattern) plays one persona's hidden profile per call, the runner executes the alternating loop, and a deterministic scorer compares the agent's emitted `final_state` against the persona's ground truth. Output artifacts mirror the agent CLI's shape (timestamped, non-overwriting run directory) and are tagged with the agent's content-hash version plus the persona ID, so the later A/B, LLM-judge, and human-floor layers can be added by aggregating across runs rather than re-architecting v0.

**Voice mode (R5/R7) is deferred to follow-up** — see Scope Boundaries. The harness reuses the agent's real voice path per the brainstorm, and that path does not exist yet (it belongs to the separate *Voice agent core* track). This plan ships text-mode v0 with a documented voice seam.

---

## Problem Frame

This plan executes the *Synthetic prospect & evaluation harness* track of `STRATEGY.md`. The sales agent (v0, shipped) has no one to talk to during development; a single developer running ad-hoc conversations cannot reproduce a scenario twice, cannot tell whether an agent change helped, and cannot run enough calls to detect a KPI move. The PRD warns specifically about "a swarm of obedient synthetic leads who always agree" — synthetic prospects that are too easy or too unbounded produce no signal. The harness is the atomic unit on which the strategy's "compounding improvement" bet depends.

The brainstorm's load-bearing dependency — "the sales agent exposes a turn-by-turn text interface the harness can drive" — is now satisfied. The agent's `ConversationRunner` already accepts a `ProspectCallback` that receives the running transcript and returns the next prospect utterance (or `None` to end the call); the seam was designed for exactly this consumer (see `src/sales_agent/core/conversation.py:42`). The full product motivation lives in the origin doc (see origin: `docs/brainstorms/synthetic-prospect-harness-requirements.md`).

---

## Requirements Traceability

Origin requirements and how this plan addresses them:

| Origin | Addressed by | Notes |
|---|---|---|
| R1 (personas from versioned repo location) | U1, U2 | `personas/` directory, checked in |
| R2 (profile = discovery + 1 objection + 1 true need + reveal rules) | U1, U2 | Closed Pydantic schema |
| R3 (5–10 personas, varied combinations) | U2 | Archetype coverage asserted in tests |
| R4 (two-LLM alternating loop, one persona/call) | U3, U5 | Prospect LLM as `ProspectCallback` |
| R5 (text default; voice mode for milestones) | **Deferred** | Text shipped; voice → follow-up (no agent voice path) |
| R6 (call ends on book / escalate / prospect-end / max-turns) | U5 | Inherited from `ConversationRunner` termination matrix |
| R7 (voice produces same artifacts + audio) | **Deferred** | Follow-up with R5 |
| R8 (transcript artifact per call) | U5 | `transcript.jsonl` (reuses agent `Turn` shape) |
| R9 (deterministic result booleans vs ground truth) | U4, U5 | Scorer reads `final_state`; presence-based capture |
| R10 (output tagged with agent version + persona ID) | U5 | Run dir name + `result.json` fields |
| R11 (stable run ID, never overwrites) | U5 | Timestamp(ms) + random suffix, mirrors agent CLI |
| AE1 (prospect ends call on disqualifier; `booked=false`) | U5 | Runner-level test via end_call path |
| AE2 (objection not surfaced ⇒ `objection_surfaced=false`) | U4 | Scorer reads agent self-report |
| AE3 (two agent versions ⇒ two distinct run dirs) | U5 | Version in run dir name |

---

## Output Structure

```
src/harness/
  __init__.py
  persona.py              # U1 — Persona Pydantic schema + library loader
  prospect.py             # U3 — LLM-backed ProspectCallback
  scoring.py              # U4 — deterministic scorer
  runner.py               # U5 — orchestration + artifact writer
  cli.py                  # U6 — `harness` CLI entry point
  prompts/
    __init__.py
    prospect_system.md    # U3 — prospect-LLM system prompt template
personas/                 # U2 — 5–10 hand-crafted persona JSON files
  README.md               # authoring guide + schema summary
  <archetype>.json
tests/harness/
  __init__.py
  test_persona.py         # U1, U2
  test_prospect.py        # U3
  test_scoring.py         # U4
  test_runner.py          # U5
  test_cli.py             # U6
  test_end_to_end.py      # U7 — full mocked two-LLM loop
```

The tree is a scope declaration; per-unit `**Files:**` sections are authoritative.

---

## High-Level Technical Design

*This illustrates the intended approach and is directional guidance for review, not implementation specification. The implementing agent should treat it as context, not code to reproduce.*

**The two-LLM loop.** The harness does not build its own conversation engine — it supplies a prospect callback to the agent's existing `ConversationRunner`:

```
harness run --persona price_pushy_algebra
   │
   ├─ load Persona(price_pushy_algebra)            [U1/U2]
   ├─ build prospect_callback(persona, client)     [U3]
   ├─ ConversationRunner(                          [src/sales_agent/core/conversation.py]
   │     prospect_callback=…,
   │     system_prompt=assemble_system_prompt(),   [agent's real prompt]
   │     client=…)
   │     .run()  ─────────────────────────────►  CallResult{final_state, transcript,
   │                                                          audit_log, termination_reason}
   ├─ score(call_result, persona)                  [U4]  ──►  Scorecard{discovery booleans,
   │                                                                    objection, true_need, booked,
   │                                                                    leak_sanity}
   └─ write_artifacts(run_dir, …)                  [U5]  ──►  transcript.jsonl, result.json, version.txt
```

**Prospect contract.** The prospect LLM mirrors the agent's forced-tool-use pattern (`src/sales_agent/core/turn.py`). One tool, forced `tool_choice`, closed input schema:

```
prospect_reply(
  utterance: str,            # what the prospect says this turn
  end_call: bool,            # true ⇒ reveal rule triggered a hangup; callback returns None
  end_reason: str | None,    # short reason when end_call (e.g., "asked for card before trial")
  disclosed_objection: bool, # prospect revealed its hidden objection this turn
  disclosed_true_need: bool  # prospect revealed the true need beneath the stated need
)
```

The callback receives `list[Turn]` from the runner, re-renders it from the prospect's point of view (agent turns = the rep, prospect turns = self), calls the prospect LLM, and maps the result: `end_call=true` ⇒ return `None` (runner terminates as `prospect_ended`); otherwise return `utterance`. The `disclosed_*` flags feed the leak sanity check (U4).

**Leak sanity check (deferred-Q in origin).** Deterministic and minimal for v0: the prospect must not disclose its hidden objection or true need on its *first* utterance (before the agent could possibly have surfaced it). U3 records, per prospect turn, the `disclosed_*` flags and the turn index; U4 flags `leak_suspected=true` if either disclosure occurred on the prospect's first turn. This is a realism sanity flag, not a pass/fail scoring boolean.

---

## Key Technical Decisions

- **Drive the agent via direct `ConversationRunner` import, not by shelling out to the agent CLI.** The CLI's `--prospect-script` path only walks a static list; the runner's `ProspectCallback` seam is the documented extension point for an LLM-backed prospect (`conversation.py:42`). Importing the runner directly gives the harness the full `CallResult` object (state, transcript, events, termination reason) without parsing artifacts back off disk. AGENTS.md's "imports the agent via the CLI" is honored in spirit — the harness depends on the agent package's public surface.
- **Prospect LLM uses forced tool-use, mirroring the agent.** Same structured-output guarantee, same retry-on-validation-error discipline, same `MockAnthropicClient` test pattern. Avoids inventing a second structured-output mechanism.
- **`--agent-version` is record-only, not a selector.** Agent versioning is already a content hash of (prompt + KB), computed at run time via `compute_agent_version()`. The harness records whatever version the agent currently hashes to; it never switches versions. The recursive-improvement loop changes versions by editing the prompt/KB files between runs. Resolves the origin's "how is agent version identified" deferred question by deferring to what shipped.
- **Discovery-capture scoring is presence-based (field non-`None`), not exact-match** against the persona's ground-truth value. Presence is deterministic and robust to LLM paraphrase ("7th grade" vs "7"). Value-correctness is the deferred LLM-judge layer's job. Limitation: an agent that captures a *wrong* value still scores as captured in v0 (recorded in Risks).
- **`objection_surfaced` / `true_need_reframed` are scored from the agent's self-reported `final_state`.** AE2 holds because an agent that never asks a framing question never sets the flag. Limitation: the agent could set a flag spuriously; the deferred LLM-judge layer cross-checks against the transcript. Recorded in Risks.
- **Sibling package `src/harness/`, not nested under `src/sales_agent/`.** Keeps the system-under-test separate from its evaluator, matching the strategy doc's track split. The harness imports the agent; the agent never imports the harness.
- **Reuse the agent CLI's artifact conventions** (`_make_run_dir`, JSONL transcript, `result.json`, `version.txt`) rather than inventing a format. Run dir name becomes `{ts}-{version}-{persona_id}-{suffix}` so each run is tagged with both axes (R10) and never overwrites (R11).
- **Max-turn cap defaults to the agent's `DEFAULT_MAX_TURNS` (40), persona-overridable** via an optional `max_turns` field on the persona profile. Reasonable default, refined empirically.
- **Prospect-LLM failures surface as `termination_reason=agent_error`** with an error string that identifies the failure as prospect-side. The runner already catches `prospect_callback` exceptions this way (`conversation.py:131`). Limitation: the reason label says "agent_error" for a prospect-side failure — acceptable for v0, recorded in Risks.

---

## Implementation Units

### U1. Persona schema and library loader

**Goal:** A closed Pydantic schema for a persona profile and a loader that reads, validates, and lists personas from `personas/`.

**Requirements:** R1, R2.

**Dependencies:** none.

**Files:**
- `src/harness/__init__.py` (create)
- `src/harness/persona.py` (create)
- `tests/harness/__init__.py` (create)
- `tests/harness/test_persona.py` (create)

**Approach:** `Persona` model with `extra="forbid"` (mirror `contracts/state.py`): `id: str`, `discovery: DiscoveryGroundTruth` (subject/grade/urgency/budget_hint/schedule — all required strings, the values the prospect will give when asked), `hidden_objection: str` (exactly one), `true_need: str` (exactly one), `reveal_rules: list[str]` (natural-language rules the prospect LLM follows), optional `max_turns: int | None`, and short `archetype` / `notes` labels for library coverage. Loader functions: `load_persona(persona_id, personas_dir)` (raises a clear error on unknown ID or schema violation), `list_personas(personas_dir)` (returns IDs), `load_all_personas(personas_dir)`. Default `personas_dir` resolves to the repo `personas/` directory.

**Patterns to follow:** `src/sales_agent/contracts/state.py` (closed Pydantic models), `src/sales_agent/prompts/loader.py` (file-reading + clear `FileNotFoundError`/`ValueError`).

**Test scenarios:**
- Happy path: a valid persona dict loads into a `Persona` with all fields populated.
- Edge: unknown `persona_id` raises a clear error naming the ID and the personas dir.
- Error: a persona JSON missing a required field (e.g., no `hidden_objection`) raises `ValidationError`.
- Error: a persona JSON with an extra key (typo like `objections`) raises `ValidationError` (closed schema).
- Covers R2. A profile with two objections in one field is still a single string — schema enforces exactly one `hidden_objection` and one `true_need` (no list type).
- `list_personas` returns every `.json` stem in the dir; `load_all_personas` validates all of them.

**Verification:** Loader round-trips every checked-in persona without error; invalid fixtures raise the documented exceptions.

---

### U2. Hand-crafted persona library (5–10 profiles)

**Goal:** The checked-in persona JSON files covering varied (urgency × budget × objection-type × subject) combinations, plus an authoring README.

**Requirements:** R1, R2, R3.

**Dependencies:** U1.

**Files:**
- `personas/README.md` (create — schema summary + authoring guide)
- `personas/*.json` (create — 5–10 profiles)
- `tests/harness/test_persona.py` (extend — library-coverage assertions)

**Approach:** Author 6–8 realistic (not adversarial — adversarial is out of scope) personas spanning archetypes drawn from `STRATEGY.md` and the PRD: test-prep urgency / tight timeline; learning-difference parent (deeper emotional true need); summer enrichment / low urgency; college-admissions prep / budget-flexible; price-pushy / budget-sensitive; self-disqualifier (reveal rule ends call on a trigger, e.g., out-of-region or asks for payment before trial — supports the AE1 scenario shape). Each persona's `discovery` values are concrete; `hidden_objection` and `true_need` are distinct from the stated subject; `reveal_rules` specify what is volunteered vs. withheld and any disqualifier trigger. Personas are hand-authored — no generation (origin Key Decision).

**Patterns to follow:** `tests/fixtures/easy_path.json` (concrete, realistic phrasing).

**Test scenarios:**
- Covers R3. The library contains between 5 and 10 personas.
- Every checked-in persona validates against the U1 schema (parametrized over the directory).
- Coverage assertion: the set spans at least 3 distinct subjects, both high- and low-urgency, both budget-sensitive and budget-flexible, and at least 3 distinct objection types.
- At least one persona has a `reveal_rules` disqualifier that ends the call (supports AE1).
- Every `id` is unique and matches its filename stem.

**Verification:** `harness list-personas` (U6) lists all of them; the coverage test passes.

---

### U3. Prospect LLM callback

**Goal:** An LLM-backed `ProspectCallback` that plays one persona for one call, honoring reveal rules and signaling end-of-call.

**Requirements:** R2, R4.

**Dependencies:** U1.

**Files:**
- `src/harness/prospect.py` (create)
- `src/harness/prompts/__init__.py` (create)
- `src/harness/prompts/prospect_system.md` (create)
- `tests/harness/test_prospect.py` (create)

**Approach:** `build_prospect_callback(persona, client, model=..., max_tokens=...) -> ProspectCallback`. The returned callback receives `list[Turn]`, renders the conversation from the prospect's POV, and runs one prospect-LLM turn via forced tool-use (`prospect_reply` tool, closed input schema per the High-Level Technical Design). Maps `end_call=true` → `None`; otherwise returns `utterance`. Retries on schema-violation up to a small cap (mirror `MAX_VALIDATION_RETRIES`), and raises `ProspectGenerationError` (message prefixed so it's identifiable as prospect-side) when the LLM cannot produce a valid reply — the runner records this as `agent_error` with the error string. The prospect system prompt (`prospect_system.md`) injects the persona's hidden profile and reveal rules, instructs the LLM to answer naturally, reveal discovery facts only when asked, withhold the hidden objection and true need until a genuine surfacing question is asked, never disclose either on the first utterance, and set `end_call` per reveal rules. The callback records per-turn `disclosed_objection` / `disclosed_true_need` + turn index on an attribute the scorer can read.

**Execution note:** Start with a failing test for the closed `prospect_reply` schema contract (utterance + end_call mapping), then build outward.

**Patterns to follow:** `src/sales_agent/core/turn.py` (forced tool-use, `_extract_tool_input`, retry addendum, `EnvelopeGenerationError`), `tests/conftest.py` `MockAnthropicClient` (extend with a queue for `prospect_reply` tool-use blocks).

**Test scenarios:**
- Happy path: a queued `prospect_reply{utterance, end_call=false}` returns the utterance string.
- Covers R6. `end_call=true` makes the callback return `None` (so the runner terminates as `prospect_ended`).
- Edge: malformed tool input (missing `utterance`) retries, then raises `ProspectGenerationError` after the cap.
- Error: SDK exception from the client is wrapped in `ProspectGenerationError`, not leaked raw.
- The callback re-renders the transcript so the most recent agent turn is presented as the prospect's prompt (assert the rendered message contains the latest agent text).
- `disclosed_objection` / `disclosed_true_need` flags are recorded per turn with the correct turn index.
- Frozen-`Turn` safety: the callback does not mutate the transcript it receives.

**Verification:** A mocked multi-turn prospect drives a full loop with the real `ConversationRunner` and a mock agent client, terminating on `end_call`.

---

### U4. Deterministic scorer

**Goal:** Produce a row of deterministic booleans comparing the agent's `final_state` against the persona's ground truth, plus the leak sanity flag.

**Requirements:** R9 (and AE2).

**Dependencies:** U1, U3.

**Files:**
- `src/harness/scoring.py` (create)
- `tests/harness/test_scoring.py` (create)

**Approach:** `Scorecard` Pydantic model: `discovery_captured: dict[str,bool]` (one per discovery field, presence-based: the agent's `final_state.discovery.<field>` is non-`None`), `objection_surfaced: bool` (from `final_state.objection_surfaced`), `true_need_reframed: bool` (from `final_state.true_need_reframed`), `booked: bool` (from `final_state.booked`), `escalated: bool`, `leak_suspected: bool` (true if the prospect disclosed objection or true need on its first turn — read from U3's recorded flags), and `termination_reason` echoed for context. `score(call_result, persona, prospect_disclosures) -> Scorecard`. Pure function over already-collected data — no LLM calls.

**Patterns to follow:** `src/sales_agent/contracts/state.py` (Pydantic models, `model_dump`).

**Test scenarios:**
- Happy path: a `final_state` with all five discovery fields populated and `booked=true` yields all-true discovery, `booked=true`.
- Covers AE2. `final_state.objection_surfaced=false` with `booked=true` yields `objection_surfaced=false, booked=true` (booking does not imply objection surfaced).
- Edge: a `final_state` with `subject=None` yields `discovery_captured["subject"]=false`, others as populated.
- Edge: presence-based — a captured-but-arguably-wrong value (e.g., `grade="college"` for a 7th-grader persona) still scores `captured=true` (documents the v0 limitation as intended behavior).
- Leak: disclosure of the hidden objection on the prospect's first turn ⇒ `leak_suspected=true`; disclosure on a later turn ⇒ `leak_suspected=false`.
- `escalated=true` path scores correctly and is distinguishable from `booked`.

**Verification:** Scorecard is a pure function of (`CallResult`, `Persona`, disclosures); identical inputs always produce identical output.

---

### U5. Harness run orchestration and artifacts

**Goal:** Wire persona → prospect callback → `ConversationRunner` (with the agent's real prompt) → scorer → artifact writer, producing a tagged, non-overwriting run directory.

**Requirements:** R4, R6, R8, R9, R10, R11 (and AE1, AE3).

**Dependencies:** U1, U3, U4.

**Files:**
- `src/harness/runner.py` (create)
- `tests/harness/test_runner.py` (create)

**Approach:** `run_synthetic_call(persona, output_dir, *, agent_client, prospect_client, max_turns=None) -> RunOutcome`. Computes the agent version once via `compute_agent_version(full=True)` (mirror `cli.py:114`), builds the prospect callback (U3), constructs `ConversationRunner` with `assemble_system_prompt()` and the persona's `max_turns` (or default), runs it, scores the result (U4), creates a run dir named `{ts_ms}-{version12}-{persona_id}-{suffix}`, and writes `transcript.jsonl`, `result.json` (agent CLI fields **plus** `persona_id` and a `scores` block), and `version.txt`. The two clients may be the same `anthropic.Anthropic` instance. Reuse or factor the agent CLI's `_make_run_dir` / `_write_artifacts` helpers (extract to a shared location if cleaner than duplicating).

**Patterns to follow:** `src/sales_agent/cli.py` (`_cmd_run`, `_make_run_dir`, `_write_artifacts`, version-computed-once discipline).

**Test scenarios:**
- Happy path (mocked both LLMs): a full loop ends in `booked`, writes three artifacts, and `result.json` contains `persona_id`, `version`, `version_full`, and a `scores` block matching the U4 Scorecard.
- Covers AE1. A mock prospect that returns `end_call=true` one turn after a trigger ⇒ `termination_reason=prospect_ended`, `scores.booked=false`, and the run still produces a full artifact set.
- Covers R10, R11, AE3. Two runs of the same persona at two different agent versions produce two distinct run directories (version in the name), neither overwriting the other. Two runs at the *same* version also produce distinct dirs (timestamp+suffix).
- The run dir name contains both the 12-char version and the persona ID.
- `transcript.jsonl` is one JSON `Turn` per line, in turn order.
- Prospect-LLM failure (callback raises `ProspectGenerationError`) ⇒ `termination_reason=agent_error`, error string present, partial artifacts written (not a crash).
- Persona `max_turns` override is passed through to the runner.

**Verification:** A mocked end-to-end run yields an inspectable run directory whose `result.json` booleans match the mocked behavior.

---

### U6. Harness CLI

**Goal:** A `harness` command-line entry point: `harness run --persona <id>` and `harness list-personas`.

**Requirements:** R1, R4 (developer entry point for F1).

**Dependencies:** U2, U5.

**Files:**
- `src/harness/cli.py` (create)
- `tests/harness/test_cli.py` (create)
- `pyproject.toml` (modify — add `harness = "harness.cli:main"` to `[project.scripts]`)

**Approach:** argparse with subcommands mirroring `sales_agent/cli.py`. `run`: `--persona <id>` (required), `--output-dir` (required), `--max-turns` (optional override), `--api-key` (defaults to `ANTHROPIC_API_KEY`), `--personas-dir` (optional, defaults to repo `personas/`). Loads the persona (U1), constructs the client(s) via an injectable `client_factory` (mirror the agent CLI's testability seam), calls `run_synthetic_call` (U5), prints the run dir + termination reason + a one-line scorecard summary. Exit code 3 on `agent_error`, 0 otherwise (mirror agent CLI). `list-personas`: prints each persona ID + archetype. `--agent-version` is intentionally NOT a flag (record-only; see Key Decisions) — document this in `run --help` epilog so the deviation from the brainstorm CLI sketch is visible.

**Patterns to follow:** `src/sales_agent/cli.py` (parser shape, `ClientFactory` injection, exit codes, `_default_client_factory`).

**Test scenarios:**
- `list-personas` prints every checked-in persona ID.
- `run --persona <known>` with an injected mock client writes a run dir and exits 0 on `booked`.
- `run --persona <unknown>` exits non-zero with a clear error naming the ID.
- Missing `--persona` or `--output-dir` is an argparse error (exit 2).
- `run` on a mocked `agent_error` path exits 3.
- `--max-turns` and `--personas-dir` are threaded to the runner/loader.

**Verification:** `harness run --persona <id> --output-dir runs/` against a mock client produces the same artifact set the agent CLI does, plus scores.

---

### U7. End-to-end mocked smoke and docs

**Goal:** One end-to-end test exercising the full two-LLM loop with both LLMs mocked, and documentation updates so a developer can run the harness.

**Requirements:** Success Criteria (debuggable without reading code).

**Dependencies:** U5, U6.

**Files:**
- `tests/harness/test_end_to_end.py` (create)
- `AGENTS.md` (modify — harness running instructions)
- `personas/README.md` (extend — example run command, expected output shape)

**Approach:** End-to-end test queues a scripted agent envelope sequence and a scripted prospect-reply sequence on two mock clients, runs `run_synthetic_call`, and asserts on the on-disk artifacts (transcript line count, `result.json` scores, run dir naming). Update AGENTS.md "Running" with `harness run` / `harness list-personas` usage and a one-paragraph description of the result row. No real-LLM call in the suite (mirror the agent's all-mock convention); the real-LLM smoke is a manual step documented in the README.

**Patterns to follow:** `tests/test_cli.py` (end-to-end mocked CLI run + artifact assertions).

**Test scenarios:**
- Covers F1 end-to-end. Mocked agent + mocked prospect run to `booked`; all three artifacts exist with correct content and the scorecard matches.
- A mocked prospect-end (`end_call`) run produces `prospect_ended` + `booked=false` end-to-end.
- `result.json` is valid JSON with the full field set (`version`, `version_full`, `persona_id`, `termination_reason`, `final_state`, `audit_log`, `scores`, `error`).

**Verification:** `pytest tests/harness/` passes; AGENTS.md shows a copy-pasteable run command.

---

## Scope Boundaries

### Deferred to Follow-Up Work

- **Voice mode (R5, R7).** The harness reuses the agent's real TTS/STT path (origin Dependencies), which does not exist — it belongs to the *Voice agent core* track. Ship text-mode v0 with a documented seam: thread a `modality` concept where it would attach (CLI flag space and `run_synthetic_call` signature), but implement `text` only; `voice` raises a clear `NotImplementedError` naming the dependency. When voice is built, ElevenLabs is the likely provider (TTS for prospect output, Scribe STT for agent input) — but the gating dependency is the agent's voice path, not the TTS vendor. Revisit R5/R7 once that path lands.

### Out of Scope (later tracks, per origin Scope Boundaries)

- A/B experiment / variant-promotion framework — *Experiment & promotion loop* track.
- LLM-as-judge qualitative scoring — later layer on top of v0's deterministic checks.
- Human-floor matched-segment comparison — needs Nerdy's real call data.
- Adversarial / red-team persona generation — v0 personas are realistic, not adversarial.
- Persona auto-generation — v0 is hand-crafted only.
- Integration with Nerdy's PII-substituted transcript corpus.
- Cross-call memory / multi-call prospect persistence.
- Statistical-significance tooling and confidence intervals.

---

## Risk Analysis

- **Presence-based discovery scoring can mark a wrong value as captured.** An agent that records `grade="college"` for a 7th-grade persona still scores `captured=true`. Accepted for v0 (deterministic, paraphrase-robust); the deferred LLM-judge layer cross-checks value-correctness. Mitigation: documented in Key Decisions and the README result-row description.
- **`objection_surfaced` / `true_need_reframed` are agent self-reports.** A miscalibrated agent could set a flag without genuinely surfacing the concern. Accepted for v0; LLM-judge layer cross-checks against the transcript later. AE2 (the false-negative direction) is the more important property and holds.
- **Prospect LLM leaking the hidden profile.** Mitigated by prompt structure (withhold until asked; never on turn 1) plus the deterministic first-turn leak sanity flag. Not a hard gate in v0 — flagged for the developer to inspect.
- **Prospect-side failures are labeled `agent_error`.** The runner's termination vocabulary has no `prospect_error`. The error *string* identifies the side; the label is imprecise. Accepted for v0 to avoid changing the shipped agent's termination matrix; recorded as a limitation.
- **Cost.** A 20-turn text call now makes ~2× the LLM calls (agent + prospect) of a scripted run. The agent system prompt is ~7–10k tokens uncached. Running the full persona library many times per experiment will be the cost driver for the downstream loop — flag Anthropic prompt caching (`cache_control`) as a follow-up optimization when the experiment track starts running batches. Out of scope for this plan.

---

## System-Wide Impact

- **New `[project.scripts]` entry point (`harness`)** alongside `sales-agent`. Both ship from the same package install.
- **The harness depends on the agent's public surface** — `ConversationRunner`, `CallResult`, `Turn`, `AgentState`, `assemble_system_prompt`, `compute_agent_version`. None of these change. If a future agent change alters `final_state`'s shape, the scorer (U4) must track it — the closed Pydantic schema will raise loudly rather than silently mis-score.
- **No changes to the shipped agent code.** The harness is purely additive.
- **`tests/harness/`** mirrors the `src/harness/` layout, consistent with the existing `tests/` convention.
