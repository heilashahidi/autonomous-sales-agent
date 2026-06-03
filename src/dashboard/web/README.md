# KPI dashboard front-end

Single-page React app (React 18 via CDN, transpiled in-browser by Babel standalone —
no build step, same zero-dependency posture as the voice demo in `web/`). Served by
`dashboard.server` at `/`, talking to its JSON API:

- `GET /api/kpis` — overall + per-agent-version KPI rollup
- `GET /api/calls` — one summary row per call
- `GET /api/calls/{run_id}` — full `result.json` + parsed transcript for the drawer

## Run

```bash
uvicorn dashboard.server:app --port 8050   # then open http://localhost:8050/
# reads ./runs by default; override with DASHBOARD_RUNS_DIR=/path/to/runs
```

## Files

- `index.html` — loads React/Babel from unpkg, fonts, `style.css`, `app.jsx`
- `app.jsx` — the dashboard (KPI cards, per-version table, calls table, call drawer)
- `style.css` — DESIGN.md brand tokens (navy structure, gold graphic accent)

## Note on the CDN

React, ReactDOM, and Babel load from `unpkg.com`, so the page needs network access
the first time it is opened (browsers cache them after). This keeps the repo
build-free; for a fully offline/air-gapped deploy, vendor the three scripts into this
directory and point the `<script>` tags at the local copies.
