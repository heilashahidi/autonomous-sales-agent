# Limitations Memo

What this v0 deliberately does not do, and why. A PRD deliverable. This is the honest
boundary of the system — read it alongside FAILURE-MODES.md (how it breaks within scope)
and DECISION-LOG.md (why the boundaries are where they are).

## Scope philosophy

The PRD's scored rubric is *"a voice agent that actually sells, honest synthetic
prospects, and a loop that moves a meaningful KPI."* The technology list (OpenAI,
LangChain, TensorFlow, React, FastAPI, Docker, AWS/GCP) is read as a *suggested* stack
subordinate to that rubric (see ROADMAP.md). Where a stack item earns its place against
the rubric it is built; where it does not, the omission is reasoned below rather than
checked off for its own sake.

## Built, with bounded depth

- **Voice** — STT (OpenAI) + TTS (ElevenLabs) over a WebSocket with client-side VAD and
  barge-in. Single session; WebSocket (not WebRTC) transport; ~2–4s LLM-bound per-turn
  latency masked by a thinking indicator. WebRTC + multi-session are deferred (TODOS P2).
- **Cross-call memory** — file-per-lead store carrying discovery + framing flags +
  a transcript window. Not a database, not transactional, no concurrent-call locking;
  the LangChain-memory / shared-store swap is a documented TODO.
- **Knowledge base** — inlined into the system prompt, not retrieved. Correct at current
  size (< ~20 chunks); a LangChain RAG retriever is deferred until it grows past that.
- **Dashboard** — reads `runs/*/result.json` live on each request; no auth, no pagination,
  no time-series persistence. React via CDN (no build pipeline).

## Deliberately not built (v0)

### TensorFlow confidence model — **omitted, gated on an open question**
The PRD lists TensorFlow. The one honest use we found is a turn-level P(book) classifier
feeding the PRD's "escalate low-confidence turns" — but it is the lowest-rubric-value,
highest-effort item, and it needs a sizeable labeled corpus the n=1 experiments do not
yet provide. **Decision:** do not build until the technical contact confirms the stack
list is binding (TODOS P1). If suggested, a learned confidence model is the wrong tool at
this data scale; the agent's existing explicit escalation rules cover the same need more
transparently. This memo *is* the reasoned-omission record that gate calls for.

### LLM-judge value-correctness scoring — deferred
v0 scoring is deterministic and **presence-based**: a discovery field counts as captured
when the agent recorded any non-null value, and `objection_surfaced` / `true_need_reframed`
are the agent's self-report. This is robust to paraphrase and makes no LLM calls, but it
cannot catch a *wrong* captured value or a spuriously-claimed reframe. The LLM-judge layer
that would is scoped but unbuilt.

### Statistical significance — n=1 per persona
Experiment 001 ran one call per persona per variant. That is enough to demonstrate the
loop and trace mechanisms, not enough to make confident calls on small KPI deltas given
the run-to-run volatility documented in FAILURE-MODES.md §1.3. Multi-trial-per-cell with
confidence intervals is the next harness investment (TODOS P3).

### Cloud deployment — not run
A repo-root `Dockerfile` + `.dockerignore` and a GCP Cloud Run runbook (`docs/DEPLOY.md`)
exist; the deploy itself has not been executed (no gcloud CLI locally). The PRD permits
"web for demo purposes," which the local/Docker demo satisfies.

### Provided assets not yet integrated
The PII-substituted sales-transcript corpus the PRD says Nerdy will provide has not been
received, so personas are hand-crafted from K-12 tutoring domain knowledge rather than
fit to real transcripts (see RESEARCH-NOTES.md).

## Known correctness boundaries

- The agent self-reports terminal state; the runner defensively reconciles `booked`/
  `escalated` against the actual terminal events so `final_state` and `termination_reason`
  cannot diverge in artifacts.
- The transcript prompt window is capped (20 turns in-call; 12 carried across calls), so
  very long histories are truncated — acceptable for discovery-to-close calls, not built
  for hour-long conversations.
- Agent version = content hash of (prompt + KB + playbook) only. Model identifier, schema
  code, and assembly logic are held fixed by SDK pin + git, not by the hash (versioning.py).
