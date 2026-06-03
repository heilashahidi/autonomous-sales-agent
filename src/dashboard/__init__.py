"""KPI dashboard: aggregate per-call run artifacts into sales KPIs, served over HTTP.

The PRD's observability deliverable: transcripts, the decisions the agent made
(next question / pivot / escalate / book), and the chosen KPIs are *"accessible
through a dashboard, not buried in logs."* This package reads the same
``runs/*/result.json`` artifacts the harness and live calls already write — no new
data path — and exposes them as a JSON API (``dashboard.server``) behind a small
React front-end (``dashboard/web``).
"""
