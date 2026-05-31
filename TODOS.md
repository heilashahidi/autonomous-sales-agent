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

- [ ] **Cloud deploy (AWS or GCP)** — host the voice web demo on a public URL.
  Satisfies the AWS/GCP stack item and gives graders a clickable link. Deferred
  because "web for demo purposes" is met by a local/Docker demo + recording.
  Depends on: L1 voice + L3 dashboard existing. Effort M.

- [ ] **TensorFlow confidence model (L5, gated)** — Keras classifier on the
  harness `result.json` corpus predicting P(book) per turn; feeds the PRD's
  "escalate low-confidence turns" decision + a dashboard panel. Build only if the
  P1 confirmation says the stack is binding, or if time remains after L1–L4.
  Depends on: a corpus of synthetic calls (harness can generate), L3 dashboard to
  surface it. Effort M–L.

- [ ] **LangChain KB retriever / RAG** — move the KB from in-prompt to a
  LangChain retriever once it grows past ~20 chunks. Not needed at current scale.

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
