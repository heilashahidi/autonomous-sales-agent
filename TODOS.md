# TODOS

Deferred work, with enough context to pick up cold. See `docs/ROADMAP.md` for
the PRD-anchored framing and layer sequence.

## P1 — verify before investing

- [ ] **Confirm the Technology stack list is binding** — email
  scott.humphries@varsitytutors.com: "Is the PRD's Technology stack (OpenAI,
  LangChain, TensorFlow, React, FastAPI, Docker, AWS/GCP) a hard requirement, or
  a suggested stack?" The answer gates the TensorFlow layer (L5). If suggested,
  skip TensorFlow and document the reasoned omission in the limitations memo.

## P2 — deferred scope (in roadmap, not this sprint)

- [ ] **Cloud deploy — GCP Cloud Run (chosen)** — host the voice web demo on a public
  URL. **Decision changed 2026-06-02: GCP Cloud Run, not Railway** — follow the PRD's
  stack literally (it names AWS/GCP + Docker; Railway is not listed). Cloud Run is the
  best fit of the two PRD clouds: HTTPS by default (`getUserMedia` requires it), native
  WebSocket support (the /voice endpoint needs them), and one-command source deploy.
  Artifacts landed this session: repo-root `Dockerfile` (editable install so the
  relative `web/` path resolves; also satisfies the PRD Docker item) + `.dockerignore`.
  Runbook: **`docs/DEPLOY.md`** (gcloud commands, Secret Manager for the two keys,
  `--max-instances 1` to respect the in-memory single-session limit, `--timeout 3600`
  for long WS calls). Remaining: run the deploy with a real GCP project + auth (no
  gcloud CLI installed locally yet). Depends on: L1 voice. Effort S.
  (Prior note, superseded: Railway was chosen 2026-05-31 as "GCP-backed PaaS"; dropped
  in favor of literal PRD compliance.)

- [ ] **TensorFlow confidence model (L5, gated)** — Keras classifier on the
  harness `result.json` corpus predicting P(book) per turn; feeds the PRD's
  "escalate low-confidence turns" decision + a dashboard panel. Build only if the
  P1 confirmation says the stack is binding, or if time remains after L1–L4.
  Depends on: a corpus of synthetic calls (harness can generate), L3 dashboard to
  surface it. Effort M–L.

- [ ] **LangChain KB retriever / RAG** — move the KB from in-prompt to a
  LangChain retriever once it grows past ~20 chunks. Not needed at current scale.

- [ ] **Voice: `stream-first-sentence` latency hybrid** — escalation lever from the
  U5 perf decision. The voice cascade is LLM-bound at ~2-4s/turn because structured
  output buffers the whole envelope (`text` is a tool-call arg, not streamable). If
  the masked latency (filler + thinking indicator) feels slow in demo testing, add a
  fast streaming plain-text completion that token-streams the first sentence into
  ElevenLabs while the structured envelope completes in parallel, then reconcile.
  Why: drops perceived first-audio toward sub-second. Cons: doubles LLM calls/turn,
  adds spoken-vs-recorded drift risk (the exact thing the cascade avoided). Depends
  on: U5 landed. See U5 perf section of the langchain-openai-voice plan. Effort M.

- [ ] **Voice: WebRTC transport for cloud/production** — the demo uses WebSocket +
  client-side VAD (no SDP/ICE, trivial on localhost). For a hosted/public demo, swap
  to WebRTC behind the voice driver's transport interface: auto-timestamped audio,
  jitter resistance, near-trivial playout/interruption. Why: lower latency + robust
  barge-in over real networks. Depends on: cloud deploy (P2 above) + U5 landed. The
  transport was kept swappable for exactly this. Effort M.

- [ ] **Voice: multi-session concurrency hardening** — the U5 demo is single-session.
  A thread blocked in `model.invoke()` can't be cancelled if the prospect hangs up
  mid-LLM-call (it drains when the HTTP call returns). Fine for one session + a
  chat-model timeout; under real volume it's a thread/connection leak. Add proper
  cancellation / async LLM calls / a session pool before any multi-user hosting.
  Depends on: cloud deploy. Effort M.

## P3 — follow-ups from prior work

- [ ] **Promote the trial-structure KB fix** — variant D (experiment 001) showed
  it lifts booked-rate when combined with the playbook, but it asserts a "free
  trial" policy invented for the experiment. Promote only after Nerdy confirms
  the real trial policy. See `docs/experiments/2026-05-31-001-...`.

- [ ] **Extract shared `sales_agent.artifacts` + tool-use helpers** — once PR #1
  merges, dedupe the run-dir/artifact writers (harness vs agent CLI) and the
  forced-tool-use extraction. Noted in PR #2.

- [ ] **Multi-trial harness runs for statistical confidence** — current
  experiments are n=1/persona. Add N-runs-per-cell + confidence intervals before
  making fine-grained promote/retire calls on small KPI deltas.

- [ ] **Prompt caching** — the agent system prompt is ~7–10k tokens uncached;
  add Anthropic/OpenAI prompt caching when running large harness batches.
