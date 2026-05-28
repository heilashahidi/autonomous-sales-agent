---
title: "feat: Sales Agent v0 — All-LLM Controller with JSON Envelope Contract"
type: feat
status: completed
date: 2026-05-27
origin: docs/brainstorms/sales-agent-v0-requirements.md
---

# feat: Sales Agent v0 — All-LLM Controller with JSON Envelope Contract

## Summary

Build the v0 Nerdy K-12 sales agent as a Python package with a single-prompt LLM controller (Claude Sonnet 4.6 via Structured Outputs), a flat `{text, events, state_updates}` envelope schema, a hand-authored knowledge base stuffed into the system prompt, prompt-driven escalation, and a CLI entry point the synthetic-prospect harness will call. Updates the brainstorm's per-turn RAG decision: at v0's 5–10 chunk scale, KB-in-prompt is simpler and more reliable than retrieval — RAG infrastructure is deferred until the KB grows past ~20 chunks.

---

## Problem Frame

This plan executes Track 1 ("Voice agent core") of `STRATEGY.md` and unblocks the synthetic prospect harness (origin: `docs/brainstorms/synthetic-prospect-harness-requirements.md`), which has already been brainstormed and is waiting on this turn-by-turn contract. The full product motivation lives in the origin requirements doc (see origin: `docs/brainstorms/sales-agent-v0-requirements.md`).

---

## Requirements

- R1. Each agent turn produces a single JSON envelope with `text` (string), `events` (typed list), and `state_updates` (object); `text` is the first field in the schema to preserve forward compatibility with streaming voice migration.
- R2. The envelope is emitted via Anthropic Structured Outputs with a compiled-grammar schema; envelopes are validated by Pydantic downstream before any harness merge.
- R3. The `events` array uses a closed-set discriminated union: `discovery_question_asked`, `objection_surfaced`, `true_need_reframed`, `pivot_to_close`, `book_trial`, `escalate`.
- R4. Persistent state is owned by the agent's `state_updates` and merged turn-by-turn by the conversation runner; the agent is the only writer, the runner is the persister and reader.
- R5. State tracks at minimum the discovery fields, `objection_surfaced`, `true_need_reframed`, `booked`, `escalated` fields that the harness scores against.
- R6. Per-turn agent input is the system prompt (KB included) + transcript context + current state object. Retrieval is not part of the per-turn path in v0 (this updates origin R6 and R7; see Key Technical Decisions).
- R7. The agent's three turn-level decisions (next question / pivot / escalate) are made entirely by the LLM within the system prompt's rules — no FSM, policy file, or external rule engine.
- R8. Escalation triggers are listed in the system prompt: discount/concession requests, refund or cancellation requests, complaints, and "I don't know the answer." When triggered, the agent emits an `escalate` event in the same turn its `text` acknowledges the handoff.
- R9. Calls begin with a greeting turn (no prospect input). End when any of: agent emits `book_trial`, agent emits `escalate`, prospect ends call, or the conversation runner's max-turn cap is hit.
- R10. Each call's output is tagged with the agent version — a SHA256 content hash of the (system prompt + KB) bundle.
- R11. No cross-call memory; every call starts with empty state.
- R12. The v0 KB contains 5–10 hand-authored chunks covering Nerdy K-12 tutoring basics (pricing/packages, what Nerdy is, top-3 most common objection rebuttals). The KB is small enough to live entirely in the system prompt.
- R13. The agent does not fabricate pricing, policies, or competitive claims. When the KB cannot answer, the agent escalates or asks a clarifying question.
- R14. v0 is single line of business: Nerdy K-12 tutoring inbound only.
- R15. The agent is text-in / text-out at the contract level. The harness's milestone voice runs use the same text contract; no voice layer is built at the agent level in v0.
- R16. A CLI entry point exposes the agent to the harness: caller passes a callback that produces prospect turns; agent returns transcript + final state + audit log.

**Origin actors:** A1 (Developer), A2 (Sales agent v0), A3 (Synthetic prospect via harness), A4 (KB), A5 (Retrieval step — collapses into the system-prompt KB in v0 per Key Technical Decisions)
**Origin flows:** F1 (One agent turn), F2 (Discovery-to-close call), F3 (Escalation)
**Origin acceptance examples** (using origin's R-numbering): AE1 (covers origin R3, R5, R8), AE2 (covers origin R9), AE3 (covers origin R14), AE4 (covers origin R1, R2), AE5 (covers origin R12)

---

## Scope Boundaries

- Multi-LOB (test prep, college admissions, adult learning) — K-12 only in v0.
- Cross-call memory / prospect persistence — every call starts fresh.
- Confidence scoring or threshold-based escalation — LLM-driven only.
- Topic-based auto-escalation rules — LLM-driven only.
- Tool-use for KB lookup — KB is in the system prompt.
- RAG retrieval infrastructure (embeddings, vector store, similarity search) — deferred until KB grows past ~20 chunks.
- FSM / policy-file / external rule engine for decisioning — all-LLM controller only.
- Voice (TTS/STT) at the agent layer — harness handles milestone voice through the existing text contract.
- Outbound calling — inbound only.
- Multi-language support — English only.
- KB authoring / management UI — hand-edited markdown in the repo.
- Human-review-after-escalation flow — escalation ends the call and records the reason; downstream handling is out of scope.
- The synthetic prospect harness itself — separate plan, separate brainstorm doc.

### Deferred to Follow-Up Work

- RAG infrastructure (embedding model selection, vector store, retrieval step): build when KB content exceeds ~20 chunks or when multi-LOB KB requires per-turn relevance filtering. See `STRATEGY.md` Track 1 (Voice agent core) for the longer arc.
- Voice-streaming contract migration (token-streaming `text` field, sidecar events channel): build alongside the production voice path; v0's `text`-first schema makes this additive, not a contract break.
- Persona configurability and multi-LOB scaling: build when expanding past K-12 inbound.

---

## Context & Research

### Relevant Code and Patterns

- No existing source code (greenfield).
- Documentation patterns observed in `docs/brainstorms/`: YAML frontmatter, R-numbered requirements, F-numbered flows, AE-numbered acceptance examples, "Covered by" traceability between flows and requirements. The plan mirrors this discipline for the U-IDs below.

### Institutional Learnings

- None. `docs/solutions/` does not yet exist. Once the JSON envelope shape, conversation runner, and escalation behavior stabilize, capture them with `/ce-compound` so future plans in this repo inherit the learnings.

### External References

- [Anthropic Structured Outputs (Claude API)](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) — compiled-grammar constrained decoding; the v0 envelope schema is delivered through this path.
- [OpenAI Structured Outputs introduction](https://openai.com/index/introducing-structured-outputs-in-the-api/) — alternative provider path documented; not used in v0.
- [Structured Output Reliability in Production (Apr 2026)](https://tianpan.co/blog/2026-04-20-structured-output-reliability-production) — flat-schema guidance; the v0 envelope keeps nesting at one level and uses a discriminated union for events.
- [Evaluating Conversational Agents with Persona-driven Simulations (EMNLP 2025)](https://aclanthology.org/2025.emnlp-industry.16/) — canonical reference for the two-LLM sales-bot evaluation pattern the harness implements.
- [Tricking LLM-Based NPCs into Spilling Secrets (ProvSec 2025)](https://arxiv.org/html/2508.19288) — hidden-profile leakage failure mode; relevant to the harness, not v0 of the agent, but flagged here so harness planning inherits the citation.
- [LiveKit Voice Agent Architecture](https://livekit.com/blog/voice-agent-architecture-stt-llm-tts-pipelines-explained) — production voice patterns; informs the `text`-first schema choice in U4.

---

## Key Technical Decisions

- **LLM provider: Anthropic Claude Sonnet 4.6 via Structured Outputs.** Rationale: 2026 research nods to better content quality for sales conversation; structured-output reliability is comparable to OpenAI's strict json_schema; compiled-grammar mode delivers <0.1% schema violation in production. Cost is acceptable at one structured call per turn.
- **KB-stuffed in the system prompt, not RAG-prepended per turn.** Rationale: at 5–10 chunks the full KB is ~2–5k tokens; including it once in the system prompt is cheaper than embedding+similarity infrastructure and eliminates a per-turn retrieval failure mode. Updates origin R6 and R7. RAG infrastructure moves to "Deferred to Follow-Up Work" — build when KB exceeds ~20 chunks.
- **JSON envelope schema is flat (max 1 level of nesting), `text` first.** Rationale: research flags deep nesting as a known constrained-decoding drift source. `text`-first preserves forward compatibility with streaming-voice migration — a future voice consumer can split tokens off the `text` field as they arrive without breaking the contract for existing callers.
- **`events` is a closed-set discriminated union; `state_updates` is a typed dict.** Rationale: closed events prevent vocabulary drift across prompt revisions; the dict shape for state lets the agent add fields without schema changes when needed.
- **Agent version = SHA256 content hash of (system prompt + KB).** Rationale: the bundle directly identifies behavior; a git SHA of the codebase changes when test code changes (which doesn't affect agent behavior); a manual semver requires discipline the user shouldn't have to enforce. The hash is computed at runtime and tagged on every output artifact.
- **Pydantic for downstream validation of every envelope.** Rationale: even constrained-decoded outputs should be validated at the application boundary. Pydantic models also serve as the typed surface the harness imports.
- **uv + Python 3.12+ + pytest.** Rationale: 2026-standard Python tooling; fast install, lockfile-managed, no virtualenv ceremony.

---

## Open Questions

### Resolved During Planning

- LLM provider for v0 — Anthropic Claude Sonnet 4.6 (research-anchored; see Key Technical Decisions).
- Embedding model and retrieval infra — N/A in v0 (KB is in the system prompt; retrieval is deferred).
- Agent versioning scheme — SHA256 content hash of (system prompt + KB).
- Event vocabulary closed set — six events (see R3).
- Conversation runner termination conditions — four conditions (see R9).
- Voice-streaming contract migration path — `text`-first envelope ordering preserves additive migration; no v0 code touches it.

### Deferred to Implementation

- Exact wording of the system-prompt escalation rules: trigger list is decided; the phrasing that gets the LLM to follow them reliably is iteration-driven and will be tuned during U3 and validated via the harness.
- Max-turn cap default value: pick a sensible default (e.g., 40) during U6 and document; persona-configurable override is a harness concern.
- Persona name (if any) and voice/tone in the system prompt: write a v0 default during U3; iteration is expected.
- Retry policy for structured-output schema-violation (in the unlikely event the constrained decoder fails): pick a small retry count during U5 and log every attempt.

---

## Output Structure

    autonomous-sales-agent/
    ├── pyproject.toml
    ├── uv.lock
    ├── AGENTS.md
    ├── README.md
    ├── .gitignore
    ├── src/
    │   └── sales_agent/
    │       ├── __init__.py
    │       ├── cli.py
    │       ├── versioning.py
    │       ├── contracts/
    │       │   ├── __init__.py
    │       │   ├── envelope.py
    │       │   ├── events.py
    │       │   └── state.py
    │       ├── core/
    │       │   ├── __init__.py
    │       │   ├── turn.py
    │       │   └── conversation.py
    │       ├── prompts/
    │       │   ├── __init__.py
    │       │   ├── loader.py
    │       │   └── v0_system.md
    │       └── kb/
    │           ├── __init__.py
    │           └── k12_tutoring.md
    └── tests/
        ├── __init__.py
        ├── conftest.py
        ├── test_versioning.py
        ├── test_cli.py
        ├── contracts/
        │   ├── __init__.py
        │   ├── test_envelope.py
        │   ├── test_events.py
        │   └── test_state.py
        ├── core/
        │   ├── __init__.py
        │   ├── test_turn.py
        │   └── test_conversation.py
        └── prompts/
            ├── __init__.py
            └── test_loader.py

---

## High-Level Technical Design

> *This illustrates the intended approach and is directional guidance for review, not implementation specification. The implementing agent should treat it as context, not code to reproduce.*

**Per-turn data flow** (one agent turn — origin flow F1):

```
prospect_turn (string)
     │
     ▼
ConversationRunner.next_turn(prospect_turn, current_state, transcript_so_far)
     │
     ▼ assembles
{
  system_prompt: <v0_system.md content, includes KB inline>,
  messages: [
    {role: "user", content: <transcript context + state snapshot + latest prospect turn>}
  ]
}
     │
     ▼ calls
anthropic.messages.create(
  model="claude-sonnet-4-6",
  response_format={"type": "json_schema", "schema": <Envelope JSON Schema>, "strict": true}
)
     │
     ▼ returns
raw_envelope_json (string)
     │
     ▼ validated by Pydantic
Envelope(
  text: str,           # field-order first for voice forward-compat
  events: list[Event], # discriminated union
  state_updates: dict
)
     │
     ▼ runner merges
current_state ← merge(current_state, envelope.state_updates)
transcript ← append(transcript, agent_turn=envelope.text, prospect_turn=…)
audit_log ← append(audit_log, envelope.events)
     │
     ▼ termination check
if any(book_trial, escalate) in envelope.events: end
elif max_turns reached: end
else: continue (caller provides next prospect_turn)
```

**Envelope schema shape** (directional — exact JSON Schema lives in `src/sales_agent/contracts/envelope.py`):

```
Envelope:
  text: string                        # FIRST field — streaming-voice forward-compat
  events: array<Event>                # closed-set discriminated union
  state_updates: object               # flexible dict; merged into persistent state

Event (discriminated by `type`):
  | DiscoveryQuestionAsked  { type, field }
  | ObjectionSurfaced       { type, objection_summary }
  | TrueNeedReframed        { type, reframe_summary }
  | PivotToClose            { type }
  | BookTrial               { type }
  | Escalate                { type, reason }
```

---

## Implementation Units

### U1. Repo scaffolding

**Goal:** Establish a runnable Python package, dependency manifest, AGENTS.md for the repo, and the directory layout shown in Output Structure.

**Requirements:** R-prerequisite (no direct R-IDs; enables every following unit)

**Dependencies:** None

**Files:**
- Create: `pyproject.toml`
- Create: `uv.lock` (generated by `uv sync`)
- Create: `AGENTS.md`
- Create: `README.md`
- Create: `.gitignore`
- Create: `src/sales_agent/__init__.py`
- Create: `src/sales_agent/contracts/__init__.py`
- Create: `src/sales_agent/core/__init__.py`
- Create: `src/sales_agent/prompts/` (directory)
- Create: `src/sales_agent/kb/` (directory)
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`

**Approach:**
- Python 3.12+ with `uv` as the package manager. `pyproject.toml` declares `anthropic` (current 2026 SDK), `pydantic ~= 2.0`, `pytest`, `pytest-cov`. No FastAPI / React / TensorFlow in v0 — keep dependencies minimal.
- `AGENTS.md` documents the agent contract entry point (the CLI from U7) and the iteration loop (edit prompt or KB → rerun harness call), so future Claude Code sessions inherit context.
- `.gitignore` covers `.venv/`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`, and the `runs/` output directory the CLI writes to.
- `tests/conftest.py` provides a `mock_anthropic_client` fixture that returns canned envelopes for deterministic unit tests.

**Patterns to follow:**
- None local. Use standard 2026 Python project conventions: `src/` layout, `pyproject.toml` as the single source of metadata, `uv` for env management.

**Test expectation:** none — pure scaffolding with no behavioral code.

**Verification:**
- `uv sync` runs cleanly.
- `pytest tests/` runs (zero tests at this stage, exit 0).
- The directory tree matches the Output Structure section.

---

### U2. Knowledge base content

**Goal:** Hand-author 5–10 K-12 tutoring KB chunks covering pricing/packages, what Nerdy is, and the top-3 most common objection rebuttals. The file is the source of truth for grounded answers in v0.

**Requirements:** R12, R13

**Dependencies:** U1

**Files:**
- Create: `src/sales_agent/kb/k12_tutoring.md`
- Create: `src/sales_agent/kb/__init__.py`
- Create: `src/sales_agent/kb/loader.py`
- Create: `tests/kb/__init__.py`
- Create: `tests/kb/test_loader.py`

**Approach:**
- Markdown file with one chunk per H2 heading; chunk IDs are H2 slugs. Categories: `# Pricing & Packages`, `# What Nerdy Is`, `# Common Objections` (with three H2 sub-chunks: anxiety-about-failing, tried-tutor-before-didnt-work, price-comparison-with-Outschool).
- `loader.py` exposes `load_kb() -> str` (returns the full markdown as a single string for system-prompt embedding) and `load_kb_chunks() -> list[KBChunk]` (returns parsed chunks with IDs for audit/logging).
- Chunks must NOT include any fabricated specifics (no invented prices, no invented policy details that aren't in the PRD). Where Nerdy specifics are unknown, the chunk says "ask the prospect to confirm with a human" — this is preferable to fabrication and is exactly what R13 enforces.

**Patterns to follow:**
- None local. The KB file is the documentation surface.

**Test scenarios:**
- Happy path: `load_kb()` returns a non-empty string containing each chunk's H2 heading.
- Happy path: `load_kb_chunks()` returns ≥ 5 and ≤ 10 chunks with unique IDs.
- Edge case: chunks file with malformed H2 headings — loader raises a clear error rather than silently returning empty.

**Verification:**
- `pytest tests/kb/` passes.
- A human reads the KB and confirms zero fabricated pricing or policy specifics — anywhere unknown, the chunk defers to human handoff.

---

### U3. System prompt + escalation rules

**Goal:** Author the v0 system prompt that drives all agent behavior: persona, discovery checklist, KB inclusion point, escalation rules, JSON envelope schema (repeated inline), and 1–2 few-shot envelope examples.

**Requirements:** R7, R8, R13, R14

**Dependencies:** U2 (KB content must exist to be inlined)

**Files:**
- Create: `src/sales_agent/prompts/v0_system.md`
- Create: `src/sales_agent/prompts/__init__.py`
- Create: `src/sales_agent/prompts/loader.py`
- Create: `tests/prompts/__init__.py`
- Create: `tests/prompts/test_loader.py`

**Approach:**
- Prompt template uses a placeholder (`{{ KB_CONTENT }}`) where `loader.assemble_system_prompt()` inlines the loaded KB at call time. This keeps the prompt human-editable and the KB independently versionable while still producing a single concatenated string for the LLM.
- Prompt sections (in order): role/persona, conversation goal (book a trial OR escalate cleanly), discovery checklist (subject, grade, urgency, budget hint, schedule), grounding rules (use only KB content; never fabricate), escalation rule list (the four cases from R8), envelope schema description with the discriminated-union event list from R3, 1–2 few-shot envelope examples that demonstrate `state_updates` mechanics.
- Per 2026 research: repeat the JSON schema contract inline in the prompt even though Structured Outputs constrains it — empirically reduces drift on long calls; do NOT echo conversation history inside any JSON field (forces deep string escaping).
- Few-shot examples should NOT use real Nerdy specifics — use generic "Subject X, grade Y" placeholders that demonstrate envelope mechanics without polluting the agent's grounding behavior.

**Patterns to follow:**
- None local. This file is the v0 reference.

**Test scenarios:**
- Happy path: `assemble_system_prompt()` returns a string containing the KB markdown inlined at the placeholder location.
- Happy path: assembled prompt contains all four escalation triggers listed in R8 verbatim (regex check on the trigger phrases).
- Happy path: assembled prompt contains the six event names from R3.
- Edge case: KB loader returning empty content — assembler raises a clear error rather than producing a prompt with an empty grounding section.
- Integration: token-count check — assembled prompt under the model's input context window (well under 200k tokens — at 5–10 KB chunks this is a sanity check, not a constraint).

**Verification:**
- `pytest tests/prompts/` passes.
- A human-readable diff between iterations (e.g., `v0.1.0` vs `v0.1.1`) is small and confined to the prompt file — confirms the "edit one file to change behavior" success criterion.

---

### U4. JSON envelope schema (Pydantic)

**Goal:** Define the per-turn output contract as Pydantic models with field-order discipline, a discriminated union for events, and validation helpers. This is the contract the harness imports.

**Requirements:** R1, R2, R3, R5

**Dependencies:** U1

**Files:**
- Create: `src/sales_agent/contracts/events.py`
- Create: `src/sales_agent/contracts/state.py`
- Create: `src/sales_agent/contracts/envelope.py`
- Create: `tests/contracts/__init__.py`
- Create: `tests/contracts/test_events.py`
- Create: `tests/contracts/test_state.py`
- Create: `tests/contracts/test_envelope.py`

**Approach:**
- `events.py`: one Pydantic model per event type discriminated by a `type: Literal[...]` field. The Event union is `Annotated[Union[...], Field(discriminator="type")]`.
- `state.py`: `AgentState` model with the harness-scored fields as typed attributes (discovery sub-model with subject/grade/urgency/budget_hint/schedule, plus boolean fields for objection_surfaced, true_need_reframed, booked, escalated). Allow extra fields so the agent can add state without a schema migration.
- `envelope.py`: `Envelope` model with field order locked as `text`, then `events`, then `state_updates`. The JSON Schema generator (`Envelope.model_json_schema()`) is what U5 passes to Anthropic's `response_format`.
- A `merge_state(current: AgentState, updates: dict) -> AgentState` helper applies state updates with last-write-wins semantics and logs every merge for the audit trail.

**Technical design:** *(directional — exact field types and validators are in implementation)*

```
class Envelope(BaseModel):
    text: str          # first field — voice forward-compat
    events: list[Event]
    state_updates: dict[str, Any]

    model_config = ConfigDict(extra="forbid")  # strict envelope; deviation = bug
```

**Patterns to follow:**
- Pydantic 2.x discriminated-union pattern from official docs.

**Test scenarios:**
- Happy path: a valid envelope dict (with all three fields populated, a couple events, a small state_updates dict) parses cleanly.
- Happy path: each of the six event types parses through the discriminated union to the correct concrete model.
- Edge case: missing `text` field → validation error names the missing field. Covers AE4.
- Edge case: unknown event `type` value → validation error rejects the unknown discriminator value.
- Edge case: extra top-level fields → rejected (envelope is strict).
- Edge case: empty `events` array → valid (some turns produce no audit events).
- Edge case: `text` is empty string → valid (greeting turn variant) but flagged with a warning logger.
- Integration: `merge_state(current, envelope.state_updates)` produces an `AgentState` where the new fields appear and pre-existing fields untouched by `state_updates` are preserved. Covers AE1 (discovery state preservation across turns).
- Integration: the JSON Schema generated by `Envelope.model_json_schema()` puts `text` as the first property in the schema's property order — required for voice forward-compat.

**Verification:**
- `pytest tests/contracts/` passes.
- The schema generated from `Envelope` is the same shape that U5 sends to Anthropic — verified by an integration test that asserts on a serialized JSON Schema snapshot.

---

### U5. Single-turn agent execution

**Goal:** One function that takes (system_prompt, transcript, current_state, latest_prospect_turn) and returns a validated `Envelope` from one Claude Sonnet 4.6 call with Structured Outputs.

**Requirements:** R1, R2, R6, R7

**Dependencies:** U2, U3, U4

**Files:**
- Create: `src/sales_agent/core/turn.py`
- Create: `tests/core/__init__.py`
- Create: `tests/core/test_turn.py`

**Approach:**
- Public function: `run_turn(prospect_turn: str | None, state: AgentState, transcript: list[Turn], client: anthropic.Anthropic) -> Envelope`. `prospect_turn=None` produces the greeting turn (R9).
- Prompt assembly: `assemble_system_prompt()` from U3 supplies the system message. The user message contains a compact state snapshot (rendered from `state` via `state.model_dump_json()`) and the recent transcript (last N turns; never inside a JSON field — see U3 research caveat) plus the latest prospect turn (or "[greeting turn — no prospect input yet]").
- LLM call: `client.messages.create(model="claude-sonnet-4-6", system=…, messages=…, response_format={"type": "json_schema", "schema": Envelope.model_json_schema(), "strict": True})`. Exact SDK call signature finalized at implementation time against the current Anthropic Python SDK.
- Validation: parse the response with `Envelope.model_validate_json(raw)`. On `ValidationError`, retry up to 2 times with a prompt addendum showing the error message; if still failing, raise — the call is unrecoverable and the harness should record a failed run, not a salvaged one (covers AE4 at integration level).
- Every call logs: full system prompt hash, full user message, raw response, parsed envelope, retry count.

**Execution note:** Implement test-first against the `mock_anthropic_client` fixture from U1's `conftest.py`. Real-LLM smoke is part of U7's CLI verification, not U5's tests.

**Patterns to follow:**
- Pydantic validation pattern from U4.
- `mock_anthropic_client` fixture from U1's `conftest.py`.

**Test scenarios:**
- Happy path: mock returns a valid envelope JSON; `run_turn` returns the parsed `Envelope` unchanged.
- Happy path: greeting-turn input (`prospect_turn=None`) produces a user message containing the greeting marker, not a real prospect utterance.
- Edge case: mock returns valid JSON with extra fields → rejected by U4's strict envelope; the test asserts a `ValidationError` surfaced after retries exhausted.
- Edge case: mock returns malformed JSON → retry path fires, on second pass returns valid JSON, `run_turn` succeeds and logs both attempts.
- Edge case: mock returns malformed JSON 3 times → `run_turn` raises a domain error type (e.g., `EnvelopeGenerationError`).
- Edge case: transcript longer than the model's context — assemble step truncates oldest turns and logs a warning.
- Integration: the system prompt passed to the mocked client equals `assemble_system_prompt()` byte-for-byte (no in-flight modification by `run_turn`).
- Integration: the user message contains `state.model_dump_json()` content verbatim, not a re-rendered approximation.

**Verification:**
- `pytest tests/core/test_turn.py` passes.
- Logged call envelopes for a hand-crafted test session are inspectable and complete (system prompt, user message, raw response, parsed envelope, retry count).

---

### U6. Multi-turn conversation runner

**Goal:** Run a full call lifecycle — greeting turn, alternating turns, termination, state merge, audit log — and produce the artifacts the harness consumes.

**Requirements:** R4, R5, R9, R10, R11

**Dependencies:** U4, U5

**Files:**
- Create: `src/sales_agent/core/conversation.py`
- Create: `tests/core/test_conversation.py`

**Approach:**
- Public class: `ConversationRunner(prospect_callback: Callable[[ConversationContext], str | None], system_prompt: str, client: anthropic.Anthropic, max_turns: int = 40)`. `prospect_callback` is what the harness injects to play the synthetic prospect; returning `None` signals "prospect ended call."
- `runner.run()` returns a `CallResult` with: final state, transcript (list of `Turn(role, text, turn_index)`), audit log (list of all `Event`s collected across turns), and termination reason (`booked`, `escalated`, `prospect_ended`, `max_turns`, `agent_error`).
- Loop: turn 0 calls `run_turn(prospect_turn=None, …)` for the greeting; subsequent turns call `prospect_callback` to get the prospect's response, then `run_turn(prospect_turn, …)`. After each agent turn, `merge_state` updates the state, the runner appends to the transcript and audit log, and checks termination conditions.
- Termination check order: `EnvelopeGenerationError` from U5 (or any uncaught exception from `run_turn`) → end with `agent_error` and a captured error summary in the result; `book_trial` event → end with `booked`; `escalate` event → end with `escalated`; prospect_callback returns `None` → end with `prospect_ended`; turn count ≥ `max_turns` → end with `max_turns`.
- If `prospect_callback` raises an exception, the runner catches it, ends the call with `agent_error`, and records the exception in the result (this is a harness bug, not an agent failure, but treating it as an agent-level error keeps the CLI exit path uniform).
- State starts empty every call (R11) — no constructor argument for initial state; the runner creates a fresh `AgentState()`.

**Execution note:** Implement test-first. The termination matrix has enough branches that an integration test up-front catches off-by-one errors that unit tests would miss.

**Patterns to follow:**
- Pydantic models from U4.
- The single-turn function from U5.

**Test scenarios:**
- Happy path: scripted prospect_callback that consents to a trial after 4 turns; runner ends with `booked`, audit log contains a `book_trial` event, transcript has the right turn count. Covers F2.
- Happy path: scripted callback that asks for a 20% discount on turn 2; agent (via mock) emits `escalate` event; runner ends with `escalated` and the audit log shows the escalate event with a reason. Covers F3, AE2.
- Edge case: callback returns `None` on turn 1 (prospect hangs up immediately); runner ends with `prospect_ended`, transcript contains only the greeting + the empty prospect signal, state is mostly empty.
- Edge case: 41-turn scripted conversation with no termination event; runner ends with `max_turns` at the configured cap.
- Edge case: agent emits both `book_trial` and `escalate` in the same envelope (should be unreachable but defensively tested); runner ends with `booked` (priority order matches the termination-check order documented above) and logs a warning.
- Edge case: `run_turn` raises `EnvelopeGenerationError` mid-call (mock client triggers schema-violation retries exhausted); runner ends with `agent_error`, the partial transcript and audit log up to that turn are preserved in `CallResult`, and the error summary is captured.
- Edge case: `prospect_callback` raises an exception; runner catches it, ends with `agent_error`, records the exception summary in the result.
- Integration: state passed to `run_turn` on turn N reflects all `state_updates` from turns 0..N-1, in order. Covers AE1.
- Integration: two consecutive runner runs against the same scripted callback produce two `CallResult`s whose final states share no data. Covers AE5, R11.
- Integration: every entry in the audit log is a valid `Event` instance from U4's discriminated union (no string-typed events leak through).

**Verification:**
- `pytest tests/core/test_conversation.py` passes.
- All four termination conditions exercised in tests.
- An end-to-end mocked run produces a `CallResult` whose transcript reads as a coherent conversation in chat-style rendering.

---

### U7. Agent versioning + CLI entry + smoke test

**Goal:** Compute the agent version hash, expose a CLI the harness calls, and add a smoke test that runs one full call against a hand-crafted scripted prospect (still mocked LLM — real-LLM verification is post-implementation).

**Requirements:** R10, R16

**Dependencies:** U2, U3, U4, U5, U6

**Files:**
- Create: `src/sales_agent/versioning.py`
- Create: `src/sales_agent/cli.py`
- Create: `tests/test_versioning.py`
- Create: `tests/test_cli.py`
- Modify: `pyproject.toml` (add console_scripts entry)
- Modify: `AGENTS.md` (document the CLI entry as the harness's stable seam)

**Approach:**
- `versioning.compute_agent_version() -> str` returns SHA256 over the concatenated content of `prompts/v0_system.md` + `kb/k12_tutoring.md`, hex-encoded, truncated to 12 chars (full hash logged separately). Whitespace is normalized (single newline between sections) so cosmetic edits don't churn the hash.
- `cli.py` exposes `python -m sales_agent.cli run` (or `sales-agent run` via console_scripts) with arguments: `--prospect-script <path>` (a JSON file of pre-canned prospect turns for harness mocking) OR `--prospect-callback-module <import-path>` (for harness integration), `--output-dir <path>`, and `--max-turns <int>`. The CLI loads the system prompt and KB, instantiates the runner, runs one call, and writes `transcript.jsonl`, `result.json`, `version.txt` to the output dir.
- `result.json` shape: `{version, termination_reason, final_state, audit_log_summary, error}`. `termination_reason` is one of the five values from U6 (`booked`, `escalated`, `prospect_ended`, `max_turns`, `agent_error`). `error` is populated only when `termination_reason == "agent_error"`. `transcript.jsonl` is one turn per line.
- Output directory is created by the CLI; the harness is responsible for picking a non-colliding directory per run.

**Execution note:** Smoke-test the CLI with a scripted prospect (no real LLM) before declaring v0 done. A real-LLM smoke is the user's responsibility to run after implementation, since it requires an API key and incurs cost.

**Patterns to follow:**
- The conversation runner from U6.

**Test scenarios:**
- Happy path: `compute_agent_version()` returns a stable 12-char string across repeated calls with unchanged source files.
- Happy path: whitespace-only change to `v0_system.md` (e.g., trailing newline) does not change the hash (normalization applied).
- Edge case: content change to `v0_system.md` produces a different hash. Same for `k12_tutoring.md`.
- Edge case: missing prompt or KB file — `compute_agent_version()` raises a clear error.
- Happy path: `cli run --prospect-script <fixture> --output-dir <tmp>` exits 0 and writes the three output files.
- Happy path: written `result.json` contains the version string from `compute_agent_version()` and a termination_reason from the four-value enum.
- Happy path: written `transcript.jsonl` has one valid JSON object per line with the expected turn fields.
- Edge case: `--max-turns 1` (no room for a real conversation) — CLI exits 0 with `max_turns` termination.
- Integration: full mocked end-to-end run with a 4-turn scripted prospect that ends in a booking — `result.json` records `termination_reason: "booked"`, `final_state.booked: true`, audit log includes a `book_trial` event.

**Verification:**
- `pytest tests/` passes (the full suite, end-to-end).
- `uv run sales-agent run --prospect-script tests/fixtures/easy_path.json --output-dir /tmp/v0-smoke` produces the expected output artifacts.
- `AGENTS.md` documents the CLI invocation that the harness integration will use.

---

## System-Wide Impact

- **Interaction graph:** The CLI from U7 is the stable seam the synthetic-prospect harness imports. Any change to its argument shape or output artifact format requires updating the harness brainstorm's R-IDs that describe the harness↔agent contract.
- **Error propagation:** `EnvelopeGenerationError` (U5) and prospect_callback exceptions are caught by the runner (U6), which ends the call with `termination_reason: "agent_error"` and a captured error summary. Prompt/KB loader errors (U2, U3) raise at startup before the runner exists; the CLI catches them and exits non-zero without writing artifacts. The runner does not silently swallow either class of failure — both produce visible artifacts or visible non-zero exits.
- **State lifecycle risks:** State is reset on every `ConversationRunner.run()` invocation (R11). The CLI never persists state across runs; the only persistence surface is the per-run output directory.
- **API surface parity:** None in v0 — the CLI is the only entry point. When the harness adds a Python-import-level integration mode, that becomes a second seam to keep in sync.
- **Integration coverage:** The harness↔agent contract is exercised by the U7 smoke test (mocked LLM) and again by the harness's own end-to-end smoke (separate plan). A real-LLM integration test lives in neither plan and should be added as a manual verification step before the first harness run.
- **Unchanged invariants:** Greenfield — nothing existed to preserve. Future plans (harness implementation, voice migration, multi-LOB scaling) inherit this v0 contract.

---

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| Anthropic Structured Outputs occasionally produces a schema-valid envelope with semantically wrong `events` or `state_updates` (e.g., agent emits `book_trial` without ever asking for confirmation). | The harness's deterministic scoring catches this — it's exactly the failure mode the harness is designed for. Document the failure class as a known v0 limitation; iterate via prompt tuning. |
| KB-in-prompt approach grows the system prompt as we add chunks, which slowly inflates per-turn cost and could approach context limits in late-v0. | Cap KB at ~20 chunks before triggering the deferred RAG track. Log per-turn token counts in the audit log from day one so the boundary is visible. |
| Claude Sonnet 4.6 API behavior or pricing shifts during the v0 build. | Pin the SDK version in `pyproject.toml`; abstract the LLM call behind a thin client interface in U5 so a future provider swap touches one file. |
| The agent forgets to emit `state_updates` for fields it surfaces in conversation text — visible in the harness as `field_captured = false` despite a transcript that says otherwise. | Known and expected in v0. The system prompt explicitly tells the agent every captured fact must appear in `state_updates`. Few-shot examples in U3 demonstrate the pattern. Iteration via the harness's scoring catches residuals. |
| The few-shot examples in the system prompt accidentally teach the agent to invent Nerdy-specific facts (the U3 risk warning made flesh). | Few-shot examples use generic placeholders, not real Nerdy specifics. A human-readable review of the assembled prompt is part of U3's verification. |
| Anthropic SDK API surface for Structured Outputs differs from the snippet sketched in U5's Approach (the exact `response_format` argument shape). | Implementation reads the live SDK docs and adjusts. The Pydantic-derived JSON Schema is portable across SDK iterations. |

---

## Documentation / Operational Notes

- `AGENTS.md` documents the CLI as the harness's stable seam and the "edit prompt or KB then rerun" iteration loop.
- `README.md` carries a brief project overview and a pointer to `STRATEGY.md`, the brainstorm doc, and this plan.
- Once v0 ships, capture the JSON envelope contract, the conversation runner termination matrix, and the agent-versioning scheme as a `docs/solutions/` entry via `/ce-compound` so future plans inherit the conventions.
- The audit log (per-turn `events` + token counts + raw envelopes) is the foundation for the future Track 4 ("Observability & attribution") work in `STRATEGY.md` — v0 captures the raw data; the dashboard arrives in a later plan.
- The real-LLM smoke run (one call against a hand-written scripted prospect using the live Claude Sonnet 4.6 API) is intentionally NOT in any unit's automated test scenarios — it requires an API key and incurs cost. Run it manually after U7 lands.

---

## Sources & References

- **Origin document:** [docs/brainstorms/sales-agent-v0-requirements.md](../brainstorms/sales-agent-v0-requirements.md)
- **Upstream strategy:** [STRATEGY.md](../../STRATEGY.md) — Track 1 (Voice agent core).
- **Downstream consumer:** [docs/brainstorms/synthetic-prospect-harness-requirements.md](../brainstorms/synthetic-prospect-harness-requirements.md) — the harness contract this plan unblocks.
- **Project framing:** [PRD - Nerdy.md](../../PRD%20-%20Nerdy.md)
- **External:** Anthropic Structured Outputs docs (link in Context & Research), OpenAI Structured Outputs reference, the SalesBot 2.0 EMNLP 2025 paper, LiveKit voice agent architecture.
