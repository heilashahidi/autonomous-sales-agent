# Roadmap — Framed against the Nerdy PRD

This document anchors the whole project to `PRD - Nerdy.md`. It records what the
PRD actually rewards, what's done, what's left, the scope decisions made in the
2026-05-31 CEO/strategy review, and the build sequence.

## What the PRD grades (the real rubric)

The scored criteria are in the PRD's **"What We Are Evaluating"** section: a
**voice agent that actually sells**, **honest synthetic prospects**, and a
**loop that moves a meaningful KPI**. The "Technology" list (OpenAI, LangChain,
TensorFlow, React, FastAPI, Docker, AWS/GCP) is a suggested stack, subordinate to
that rubric. The failure mode the PRD calls out is "a script reader with a voice"
that "fails when trialed by a real human" — so **voice quality and honest
evaluation outrank stack-checkbox coverage.**

## PRD coverage

| PRD requirement | Status | Layer |
|---|---|---|
| Honest synthetic prospects / self-play | ✅ Done | — (harness, PR #2) |
| Recursive improvement loop + before/after evidence | ✅ Done | — (experiment 001) |
| Ground agent in sales methodology | ✅ Done | — (playbook, PR #3) |
| Consistent persona | ✅ Done | — |
| Dynamic discovery, skip-when-known | ✅ Done | — |
| KB grounding, no hallucination | ✅ Done | — |
| Real-time decisioning (next/pivot/escalate) | ✅ Done | — |
| Transcript + outcome + version per call | ✅ Done | — |
| **Real-time voice (STT/TTS), low latency, barge-in** | ✅ Done | L1 (`src/voice/`) |
| **OpenAI framework** | ✅ Done | L1 (`providers/chat.py`) |
| **LangChain** (orchestration spine) | ✅ Done | L1 (provider seam) |
| **Cross-call memory** (min-req) | ✅ Done | L2 (`sales_agent/memory.py`) |
| **KPI dashboard** (observability deliverable) | ✅ Done | L3 (`src/dashboard/`) |
| JavaScript / React / FastAPI | ✅ Done | L3 (dashboard) + voice server |
| **Doc set** (failure-mode, limitations, research, decision log) | ✅ Done | L4 (`docs/`) |
| TensorFlow (confidence model) | ⏸ Conditional — reasoned omission | L5 (gated, see LIMITATIONS.md) |
| Docker / cloud deploy (AWS/GCP) | 🟡 Dockerfile + runbook; deploy not run | TODOS P2 |
| PII transcript corpus | ⏳ Provided later by Gauntlet | — |

## Scope decisions (CEO review, 2026-05-31, SELECTIVE EXPANSION)

| Item | Decision | Rationale |
|---|---|---|
| Voice (OpenAI Realtime) | **In scope (L1)** | The literal headline requirement; the rubric's centerpiece. |
| OpenAI provider | **In scope (L1)** | Required framework; arrives free with the LangChain refactor. |
| LangChain | **In scope (L1)** | Genuine orchestration home: provider-agnostic chat models + structured output + memory. Collapses OpenAI + LangChain + cross-call-memory into one refactor. |
| Cross-call memory | **In scope (L2)** | Stated **Minimum Requirement** ("carry over conversation history"); cheap given existing `AgentState`. |
| KPI dashboard | **In scope (L3)** | Observability **deliverable** ("through a dashboard, not buried in logs"); satisfies JS/React/FastAPI. |
| Doc set | **In scope (L4)** | Explicit deliverable: failure-mode report, limitations memo, research notes (decision log already done). |
| TensorFlow confidence model | **Conditional (L5)** | One honest use: turn-level P(book) → the PRD's "escalate low-confidence turns." Build only after confirming the stack list is binding, or if time remains. Lowest eval value, highest effort. |
| Cloud deploy (AWS/GCP) | **Deferred → TODOS** | "web for demo purposes" is satisfied by a local/Docker demo. Stack checkbox, marginal rubric value. |
| LangChain-everywhere / RAG retriever | **Deferred** | KB too small for RAG; revisit past ~20 chunks. |

## Build sequence (layers)

**L1 — Voice + OpenAI via LangChain.** Refactor the provider seam (`client.py` /
`core/turn.py`) onto LangChain chat models (`ChatOpenAI` / `ChatAnthropic`) with
`with_structured_output(Envelope)`. Make OpenAI the default, Anthropic the
fallback. Then add the OpenAI Realtime voice path + a minimal web demo channel
(STS, barge-in). Re-run the harness baseline on OpenAI.

**L2 — Cross-call memory.** Persist `AgentState` + transcript on call end, keyed
by a lead id; reload on a returning call. Backed by LangChain memory. Exercises
the PRD's "leads with full / partial / no prior info."

**L3 — KPI dashboard.** React + FastAPI reading the `result.json` artifacts:
booked-rate, discovery-completeness, escalation-rate, objection-surfaced, per
agent version. Satisfies the observability deliverable + JS/React/FastAPI.

**L4 — Doc set.** Failure-mode report, limitations memo, research notes. (Decision
log already exists at `docs/experiments/2026-05-31-001-...`.)

**L5 — TensorFlow confidence model (gated).** Keras classifier trained on the
harness's `result.json` corpus, predicting P(book) per turn → feeds
"escalate low-confidence turns" + a dashboard panel. **Gate:** confirm the stack
list is binding (email the technical contact) before investing; otherwise skip
and document the omission in the limitations memo.

## Open verification

- **Confirm with scott.humphries@varsitytutors.com** whether the Technology stack
  list is a hard requirement or a suggested stack. This single answer decides
  whether L5 (TensorFlow) is worth building. See TODOS.md.
