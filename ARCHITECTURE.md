# Architecture

How the Nerdy autonomous sales agent works, part by part — written so you can
explain it and defend the decisions behind it.

---

## 1. The one-sentence version

An all-LLM sales agent runs a turn-based discovery-to-close conversation by
emitting a **structured JSON envelope** every turn; a **synthetic-prospect
harness** plays realistic buyers against it and scores each call deterministically
so behavior can be improved and measured; and a **voice layer** wraps the exact
same text agent so a person can talk to it out loud.

## 2. The core idea (the thing to lead with in an interview)

There is **one agent brain**, and it is small and boring on purpose:

> Every turn, the LLM receives the system prompt (with the knowledge base and
> sales playbook inlined), the running transcript, the current state object, and
> the prospect's latest utterance. It returns **one validated JSON object** —
> `{ text, events, state_updates }`. Nothing else.

That envelope is the contract the entire system is built around:

- `text` — what the agent says.
- `events` — structured things that happened this turn (booked, escalated,
  objection surfaced, …), from a **closed list**.
- `state_updates` — cumulative facts learned this turn (discovery fields, flags).

Because the agent's output is structured and validated, everything else becomes
possible: deterministic scoring, a clean termination state machine, provider
swapping, and a voice adapter — all without the brain knowing any of it exists.

```
                         ┌──────────────────────────────────────────┐
                         │            ONE AGENT BRAIN                 │
   prompt + KB + playbook│  run_turn(): one structured LLM call       │
   transcript ──────────▶│  in: messages   out: Envelope{text,        │
   state object          │                       events, state}       │
   latest prospect turn  └───────────────┬──────────────────────────┘
                                          │ Envelope
            ┌─────────────────────────────┼─────────────────────────────┐
            ▼                             ▼                             ▼
   ConversationRunner            Harness (synthetic           Voice layer (U5)
   greeting → alternate          prospect + scorer)           STT → run_turn → TTS
   → terminate                   scores each call             over a WebSocket
```

## 3. Layer by layer

### 3a. The contract (`src/sales_agent/contracts/`)

The load-bearing types. Everything downstream depends on these and nothing else.

- **`envelope.py` — `Envelope`**: the per-turn output `{text, events, state_updates}`.
  `text` is deliberately the first field (so a future consumer could stream it to
  speech). `extra="forbid"` makes it a closed schema — the model can't smuggle in
  fields, and the scorer can trust its shape.
- **`events.py` — the `Event` discriminated union**: a **closed set** of six event
  types — `discovery_question_asked`, `objection_surfaced`, `true_need_reframed`,
  `pivot_to_close`, `book_trial`, `escalate`. "Discriminated union" = each event has
  a `type` literal that selects which shape it is. `book_trial`/`escalate` are the
  terminal ones.
- **`state.py` — `AgentState` / `StateUpdates` / `merge_state`**: the cumulative
  memory of one call — discovery fields (subject, grade, urgency, budget hint,
  schedule), plus `objection_surfaced` / `true_need_reframed` / `booked` /
  `escalated` flags. `merge_state` folds each turn's `state_updates` into the
  running state without losing prior facts.

**Why it matters:** the contract is the API between the LLM and the deterministic
machinery. The Python code is the contract; the prompt/KB/playbook are the behavior.

### 3b. The agent core (`src/sales_agent/core/`, `providers/`, `versioning.py`)

- **`core/turn.py` — `run_turn()`**: executes exactly one agent turn. It assembles
  the chat messages (system prompt + a user message containing the state snapshot,
  transcript window, and latest prospect turn) and calls an **injected structured-
  output runnable** once. On a validation/parse failure it retries with a correction
  message (up to a cap); on exhaustion it raises `EnvelopeGenerationError`. It does
  **not** know which LLM provider it's using.
- **`providers/chat.py` — `build_structured_model()`**: the **provider seam**. Returns
  a LangChain runnable that maps chat messages → a validated Pydantic schema, for
  either OpenAI (default) or Anthropic (fallback). It uses
  `with_structured_output(schema, method="function_calling")` — *tool-calling*, not
  OpenAI's strict JSON-schema mode, because strict mode rejects the events
  discriminated union (`oneOf` not allowed). Swapping providers is a one-argument change.
- **`core/conversation.py` — `ConversationRunner`**: owns the call lifecycle. Greeting
  turn, then alternating prospect/agent turns, until one of **five terminations**:
  `booked`, `escalated`, `prospect_ended`, `max_turns`, `agent_error`. It catches every
  failure mode (LLM failure, a misbehaving prospect callback) and turns it into an
  artifact rather than a crash. It also exposes an optional `on_agent_turn` hook (used
  by voice — see 3e). State starts empty every call (no cross-call memory yet — that's
  Layer 2 on the roadmap).
- **`prompts/loader.py` — `assemble_system_prompt()`**: stitches the system prompt +
  knowledge base + sales playbook into one prompt, read fresh from disk each call.
- **`versioning.py` — `compute_agent_version()`**: a **SHA-256 over the normalized
  prompt + KB + playbook**. This gives every behavior change a stable id, so scored
  runs can be attributed to an exact agent version (and two versions never collide in
  the run directory). The LLM model id, the schema code, and the assembly logic are
  deliberately *outside* the hash — they're held fixed by convention.
- **`cli.py`**: the `sales-agent run` command — runs one call against a scripted
  prospect and writes artifacts. This is the seam the harness and voice reuse.

### 3c. The behavior surface (`prompts/`, `kb/`, `playbook/`)

The three markdown files that *are* the agent's behavior. You change behavior by
editing these, not the Python:

- **`prompts/v0_system.md`** — role ("Hallie, a Nerdy advisor"), the turn contract,
  escalation rules, and style guardrails (e.g. don't restate the prospect's answer,
  don't open with filler).
- **`kb/k12_tutoring.md`** — grounded facts. Critically, it tells the agent what it
  must **not** invent (exact prices, policies, tutor credentials). `[CONFIRM WITH
  HUMAN: …]` markers flag values that need a human.
- **`playbook/sales_methodology.md`** — sales technique (SPIN-style discovery, surface
  the real concern beneath the stated one, handle objections by exploring not
  rebutting, close on the trial as a low-commitment next step).

### 3d. The synthetic-prospect harness (`src/harness/`) — the measurement loop

You can't improve a sales agent you can't measure. The harness is the eval engine.

- **`persona.py` — `Persona`**: a hand-crafted buyer with ground-truth discovery
  facts, exactly **one hidden objection**, exactly **one true need** beneath the
  stated one, and natural-language **reveal rules** (when to disclose what). Personas
  live in `personas/*.json` (e.g. `price_pushy_algebra`, `test_prep_crunch`).
- **`prospect.py` — `SyntheticProspect`**: an LLM playing the persona. It returns a
  structured `ProspectReply{utterance, end_call, disclosed_objection,
  disclosed_true_need}` and records per-turn **disclosures** so the scorer knows what
  was revealed and when (e.g. to flag an unrealistic first-turn "leak").
- **`runner.py`**: wires the synthetic prospect into the agent's real
  `ConversationRunner`, runs the call, scores it, and writes artifacts (the same shape
  the agent CLI writes, plus `persona_id` and a `scores` block).
- **`scoring.py`**: a **pure, deterministic** scorer (no LLM). It reads the agent's
  self-reported `final_state` and the prospect's disclosures and produces a row of
  booleans: discovery captured (per field + complete), objection surfaced, true need
  reframed, booked, escalated, leak suspected, termination reason.

**The compounding loop:** run personas → score → read what failed → edit prompt/KB/
playbook → re-run → compare scores by agent version. (See `docs/experiments/` for an
A/B/C/D run showing the playbook + trial-KB together lift the booked rate.)

### 3e. The voice layer (`src/voice/`, `web/`) — Layer 1, "voice that sells"

Voice is a **cascade I/O adapter** wrapped around the *unchanged* text agent —
**not** a speech-to-speech model. Speech in → text → the same `run_turn` → text →
speech out. This was a deliberate architecture choice (see §4).

- **`transcriber.py` — `Transcriber` / `OpenAITranscriber`**: speech-to-text (one
  utterance of audio → text), behind a protocol so it's swappable and fakeable.
- **`speaker.py` — `Speaker` / `ElevenLabsSpeaker`**: text-to-speech, streaming audio
  chunks from ElevenLabs (voice "Hallie", low-latency `eleven_flash_v2_5`). Streaming
  + abortable so playback starts fast and can be cut for barge-in.
- **`driver.py` — `VoiceDriver`**: the bridge. It supplies the runner's
  `prospect_callback` (block on the next final transcript) and consumes the
  `on_agent_turn` hook (speak each turn, including the terminal "booked" line). It
  records what actually played, runs the synchronous runner in an executor, and
  emits transcript events for the UI.
- **`server.py` — FastAPI WebSocket**: `WebSocketAudioChannel` bridges the *synchronous*
  driver (in a thread) to the *async* WebSocket via a thread-safe queue + an interrupt
  event. It streams audio + control messages (`listening` / `speaking_start` /
  `speaking_end` / `transcript` / `done`) and serves the web app at `/`.
- **`web/` — vanilla-JS front-end**: mic capture + client-side voice-activity
  detection, the single morphing "orb" UI (idle → listening → thinking → speaking),
  a live transcript, outcome-specific terminal states (the "Trial booked!" payoff),
  and a **type-instead fallback** for when there's no mic. Design tokens in `DESIGN.md`.

### 3f. Artifacts (`src/sales_agent/artifacts.py`)

One shared writer used by the CLI, the harness, and voice, so a call from any path
produces the same on-disk record: `transcript.jsonl`, `result.json`
(version, final state, audit log of events, and — for harness runs — persona id +
scores), and `version.txt`. These files are what the eval/KPI loop consumes.

## 4. Key design decisions (the interview gold)

| Decision | Why | The tradeoff |
|----------|-----|--------------|
| **Structured JSON envelope, all-LLM controller** | One validated output unlocks deterministic scoring, a clean termination FSM, and provider/voice reuse. | The model must always produce valid JSON; we retry + validate to enforce it. |
| **Tool-calling, not strict JSON-schema** | OpenAI strict mode rejects the events discriminated union (`oneOf`). Tool-calling accepts it and works on both providers. | Slightly looser than strict mode; we re-validate with Pydantic. |
| **Provider seam (LangChain)** | Swap OpenAI ↔ Anthropic with one argument; the brain stays provider-agnostic. | A dependency on LangChain's abstraction. |
| **Content-hash agent version** | Every prompt/KB/playbook change gets a stable id, so scored runs are attributable and comparable. | Must hold model id + schema fixed by convention (they're outside the hash). |
| **Deterministic, presence-based scoring** | Reproducible, no LLM-judge variance; fast and free. | Doesn't check *value* correctness — that's a deferred LLM-judge layer. |
| **Voice = cascade adapter, not speech-to-speech** | Preserves the graded brain, events, state, version hash, and harness compatibility — voice is pure I/O. | Higher per-turn latency (LLM-bound ~2–4s); masked with a "thinking" state + filler. |
| **Synchronous runner + one additive hook** | Voice reuses the exact runner; `on_agent_turn` lets it speak each turn (incl. the terminal one) without forking the loop. | A thread-in-executor model; single-session for the demo. |
| **No invented prices/policies** | The agent represents a real company; fabricating pricing is a liability. Price objections are handled by reframing to value + the trial, never by quoting or discounting. | Can't give a hard number live; that's confirmed at the trial. |

## 5. Two failure modes worth knowing (came out of live voice testing)

- **The agent heard itself.** Browser `<audio>` playback isn't covered by the WebRTC
  echo canceller, so the open mic captured Hallie's own voice and STT *hallucinated*
  phantom turns (silence → "thank you"/"谢谢"). Fix: only capture when the agent is
  silent (not during playback) + a speech-confidence gate (an utterance must peak like
  speech). Lesson: voice agents must never transcribe their own output.
- **Terminal audio got clipped.** The server sends `done` right after *sending* the
  final audio bytes, but the browser is still *playing* them — stopping on `done`
  chopped off the booking confirmation. Fix: let buffered audio finish; the terminal
  card shows alongside it. The booking itself was always recorded correctly; only the
  audio was clipped.

## 6. Likely interview questions, crisp answers

- **"Walk me through what happens on one turn."** The runner gives `run_turn` the
  prompt + state + transcript + latest prospect line; it makes one structured LLM call
  via the provider seam; it gets back a validated `Envelope`; the runner appends the
  turn, merges `state_updates`, records `events`, checks for a terminal event, and
  loops.
- **"How do you know it's any good?"** The synthetic-prospect harness runs hand-built
  personas against it and scores each call deterministically (discovery captured,
  objection surfaced, booked, etc.). Behavior changes are attributed to a content-hash
  agent version, so I can A/B prompt/KB edits by score.
- **"Why not a single speech-to-speech model for voice?"** It would discard the
  structured brain, the events/state, the version hash, and harness compatibility — all
  the things that make the agent measurable and safe. The cascade keeps voice as pure
  I/O around the same brain. The cost is latency, which I mask in the UI.
- **"How do you stop it from lying about price?"** The KB forbids quoting prices or
  inventing policy; price objections are reframed to value and closed on the trial.
  Only an explicit discount/concession ask escalates to a human.
- **"What would you build next?"** Cross-call memory (Layer 2), a KPI dashboard
  (React + FastAPI), and a confidence model over the harness corpus to flag
  low-confidence turns for escalation. Deploy target is Railway (WebSocket + HTTPS).

## 7. Future work & productionization

### 7a. Real phone calls (telephony)

The browser demo already proves the hard part. Putting Hallie on a **real phone
number** is mostly a new `AudioChannel` implementation — the driver, runner, brain,
STT, and TTS stay unchanged. That reuse is the whole point of the channel seam.

```
   Caller's phone ──PSTN──▶ Twilio number ──webhook(TwiML)──▶ our server
        │                                   <Connect><Stream wss://…/voice-twilio>
        ▼                                              │ media frames (8kHz μ-law)
   audio in/out  ◀──────── Twilio Media Stream (WS) ───┤
                                                       ▼
                                   TwilioAudioChannel (implements AudioChannel)
                                   listen()/play()/interrupt  →  VoiceDriver  →  run_turn
```

- **Transport:** a telephony provider (Twilio Programmable Voice / Telnyx / a SIP
  trunk) bridges the PSTN call to a WebSocket of media frames. Inbound: the number's
  webhook returns TwiML `<Connect><Stream>` pointing at our socket. Outbound: dial via
  the provider's API into the same stream.
- **What's new vs the browser:** phone audio is **8 kHz μ-law mono**, not WebM/Opus —
  transcode on the way into STT and render TTS to that format on the way out; barge-in
  uses the provider's clear/mark control messages instead of client VAD; VAD/endpointing
  moves server-side (or use the provider's); add DTMF (keypad) handling and call
  lifecycle via webhooks.
- **The work:** a `TwilioAudioChannel` satisfying the same `listen()/play()/interrupt`
  protocol, a μ-law transcode step, and a webhook endpoint. Everything below the channel
  is reused as-is. (For lowest latency, a provider with built-in speech-to-speech or
  WebRTC media can replace the cascade per-leg without touching the agent.)

### 7b. Scaling to many concurrent calls

- **Concurrency model:** today is single-session (the sync runner runs in an executor;
  a blocked LLM call can't be cancelled — a known TODO). For volume: make the LLM/STT/TTS
  calls async (or a worker pool), add per-call timeouts + cancellation, and bound
  resources per call. Each call is **independent** (no shared state yet), so it scales
  horizontally.
- **Topology:** stateless app servers behind a load balancer; a call's WebSocket is
  pinned to one instance for its lifetime; autoscale on **concurrent-call count**.
- **Latency at scale:** the LLM turn dominates (~2–4s). Levers: prompt caching on the
  long system prefix, a faster model for simple turns, the parked *stream-first-sentence*
  hybrid, and regional STT/TTS endpoints.
- **State & persistence:** move artifacts from local disk to object storage (S3/GCS) plus
  a database of call records + KPIs. Cross-call memory (Layer 2) needs a per-customer
  profile store so a returning caller is recognized.
- **Reliability:** retry transient STT/TTS errors, circuit-break around providers, and
  **fail over OpenAI→Anthropic** (the provider seam already makes this a config change);
  dead-letter failed calls for replay.
- **Quality as a deploy gate:** promote the synthetic-prospect harness into CI — run the
  persona suite on every prompt/KB/playbook change and block deploys that regress the
  booked rate. Add the LLM-judge layer for value-correctness and multi-trial runs for
  statistical confidence (both are TODOs).
- **Observability:** per-call tracing, the KPI dashboard (Layer 3) over the scored
  corpus, and alerting on booked-rate / escalation-rate drift.
- **Deploy path:** Railway for the demo (WebSocket + HTTPS) → containerized (Docker) on
  GCP/AWS with autoscaling for production.

## 8. Map of the repo

```
src/sales_agent/
  contracts/      envelope.py · events.py · state.py     ← the contract
  core/           turn.py · conversation.py              ← the brain + lifecycle
  providers/      chat.py                                ← provider seam (LangChain)
  prompts/        loader.py · v0_system.md               ← prompt assembly + system prompt
  kb/             k12_tutoring.md                        ← grounded knowledge base
  playbook/       sales_methodology.md                   ← sales technique
  versioning.py · artifacts.py · cli.py
src/harness/      persona.py · prospect.py · runner.py · scoring.py · cli.py
src/voice/        transcriber.py · speaker.py · driver.py · server.py
web/              index.html · app.js · style.css        ← voice demo UI
personas/         *.json                                 ← synthetic buyers
docs/             ROADMAP.md · plans/ · experiments/ · brainstorms/
PRD - Nerdy.md · STRATEGY.md · DESIGN.md · TODOS.md
```

See also: `README.md` (quickstart), `STRATEGY.md` (product), `docs/ROADMAP.md` (PRD
coverage + layers), `DESIGN.md` (voice UI), `web/README.md` (run the demo).
