"""FastAPI app serving the KPI dashboard JSON API + the React front-end.

Routes::

    GET /api/kpis              overall + per-version KPI rollup
    GET /api/calls             one summary row per call (newest first)
    GET /api/calls/{run_id}    one call's full result.json + parsed transcript
    GET /                      the React (CDN) single-page dashboard

The API reads ``runs/*/result.json`` (and the sibling ``transcript.jsonl``) live on
every request — no caching, no database — so refreshing the page after a harness
batch or a live call shows the new numbers immediately. ``run_id`` is the run
directory name; it is validated to a single path segment so the call-detail route
cannot escape the runs directory.

Run it with::

    uvicorn dashboard.server:app --port 8050
    # or: python -m dashboard.server
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from dashboard.aggregate import compute_kpis, load_calls

logger = logging.getLogger(__name__)

DEFAULT_RUNS_DIR = Path("runs")
_WEB_DIR = Path(__file__).resolve().parent / "web"


def _read_transcript(run_dir: Path) -> list[dict[str, Any]]:
    """Parse a run's ``transcript.jsonl`` into a list of turn dicts (empty if absent)."""
    path = run_dir / "transcript.jsonl"
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            logger.warning("skipping malformed transcript line in %s", path)
    return rows


def create_app(runs_dir: Path = DEFAULT_RUNS_DIR) -> FastAPI:
    """Build the dashboard app reading artifacts from ``runs_dir``."""
    runs_dir = Path(runs_dir)
    app = FastAPI(title="Nerdy sales agent — KPI dashboard")

    @app.get("/api/kpis")
    def get_kpis() -> dict[str, Any]:
        return compute_kpis(load_calls(runs_dir))

    @app.get("/api/calls")
    def get_calls() -> dict[str, Any]:
        calls = load_calls(runs_dir)
        return {"calls": [c.summary() for c in calls]}

    @app.get("/api/calls/{run_id}")
    def get_call(run_id: str) -> dict[str, Any]:
        # run_id must be a single, literal directory segment — no traversal.
        if run_id != Path(run_id).name or run_id in ("", ".", ".."):
            raise HTTPException(status_code=400, detail="invalid run_id")
        run_dir = runs_dir / run_id
        result_path = run_dir / "result.json"
        if not result_path.exists():
            raise HTTPException(status_code=404, detail="call not found")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        return {
            "run_id": run_id,
            "result": result,
            "transcript": _read_transcript(run_dir),
        }

    if _WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(_WEB_DIR), html=True), name="dashboard-web")

    return app


# Module-level app for `uvicorn dashboard.server:app`. Runs dir is env-tunable.
app = create_app(Path(os.environ.get("DASHBOARD_RUNS_DIR", str(DEFAULT_RUNS_DIR))))


def main() -> None:  # pragma: no cover - thin uvicorn launcher
    import uvicorn

    uvicorn.run(
        "dashboard.server:app",
        host="127.0.0.1",
        port=int(os.environ.get("DASHBOARD_PORT", "8050")),
    )


if __name__ == "__main__":  # pragma: no cover
    main()
