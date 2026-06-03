/* KPI dashboard front-end (React 18, no build step — transpiled in-browser by Babel
   standalone). Reads the JSON API in dashboard/server.py:
     /api/kpis              overall + per-version rollup
     /api/calls             one row per call
     /api/calls/{run_id}    full result.json + transcript for the drawer
   The decisions the agent made (audit_log) are surfaced in the call drawer — the
   PRD's "decisions made ... accessible through a dashboard, not buried in logs." */
const { useState, useEffect, useCallback } = React;

const pct = (r) => `${Math.round((r || 0) * 100)}%`;

function KpiCard({ label, value, detail }) {
  return (
    <div className="kpi-card">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {detail ? <div className="detail">{detail}</div> : null}
    </div>
  );
}

function OverallKpis({ k }) {
  if (!k || !k.total_calls) {
    return (
      <div className="empty">
        No calls found yet. Run the harness (<code>harness run …</code>) or a live
        voice call, then hit Refresh.
      </div>
    );
  }
  return (
    <div className="kpi-grid">
      <KpiCard label="Calls" value={k.total_calls} detail={`${k.scored_calls} scored · ${k.returning_lead_calls} returning lead`} />
      <KpiCard label="Booked rate" value={pct(k.booked_rate)} detail={`${k.booked} / ${k.total_calls} booked`} />
      <KpiCard label="Escalation rate" value={pct(k.escalated_rate)} detail={`${k.escalated} / ${k.total_calls} escalated`} />
      <KpiCard label="Discovery complete" value={pct(k.discovery_complete_rate)} detail={`${k.discovery_complete} / ${k.total_calls} got all 5 fields`} />
      <KpiCard label="Objection surfaced" value={pct(k.objection_surfaced_rate)} />
      <KpiCard label="True-need reframed" value={pct(k.true_need_reframed_rate)} />
    </div>
  );
}

function Bar({ rate }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      <div className="bar"><span style={{ width: pct(rate) }} /></div>
      <span className="muted" style={{ fontSize: 13, minWidth: 38 }}>{pct(rate)}</span>
    </div>
  );
}

function VersionTable({ rows }) {
  if (!rows || !rows.length) return null;
  return (
    <table>
      <thead>
        <tr>
          <th>Agent version</th><th>Calls</th><th>Booked</th>
          <th>Escalated</th><th>Discovery complete</th><th>Objection</th><th>Reframe</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((v) => (
          <tr key={v.version}>
            <td><code className="ver">{v.version}</code></td>
            <td>{v.total_calls}</td>
            <td><Bar rate={v.booked_rate} /></td>
            <td><Bar rate={v.escalated_rate} /></td>
            <td><Bar rate={v.discovery_complete_rate} /></td>
            <td><Bar rate={v.objection_surfaced_rate} /></td>
            <td><Bar rate={v.true_need_reframed_rate} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const YN = ({ v }) => (v ? <span className="tick">✓</span> : <span className="cross">·</span>);

function CallsTable({ calls, onSelect }) {
  if (!calls || !calls.length) return null;
  return (
    <table>
      <thead>
        <tr>
          <th>Call</th><th>Version</th><th>Persona / Lead</th><th>Outcome</th>
          <th>Discovery</th><th>Obj</th><th>Reframe</th><th>Decisions</th>
        </tr>
      </thead>
      <tbody>
        {calls.map((c) => (
          <tr key={c.run_id} className="clickable" onClick={() => onSelect(c.run_id)}>
            <td className="muted" title={c.run_id}>{c.run_id.slice(0, 19)}</td>
            <td><code className="ver">{c.version}</code></td>
            <td>
              {c.persona_id || <span className="muted">—</span>}
              {c.is_returning_lead ? <span className="badge returning" style={{ marginLeft: 6 }}>returning ×{c.prior_call_count}</span> : null}
            </td>
            <td><span className={`badge ${c.termination_reason}`}>{c.termination_reason}</span></td>
            <td>{c.discovery_captured_count}/5 {c.discovery_complete ? <span className="tick">✓</span> : null}</td>
            <td><YN v={c.objection_surfaced} /></td>
            <td><YN v={c.true_need_reframed} /></td>
            <td className="muted">{c.n_decisions}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function describeDecision(d) {
  switch (d.type) {
    case "discovery_question_asked": return `asked about “${d.field}”`;
    case "objection_surfaced": return `surfaced objection — ${d.objection_summary}`;
    case "true_need_reframed": return `reframed to true need — ${d.reframe_summary}`;
    case "pivot_to_close": return "pivoted toward the close";
    case "book_trial": return "booked the trial";
    case "escalate": return `escalated — ${d.reason}`;
    default: return d.type;
  }
}

function CallDrawer({ runId, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    setData(null); setError(null);
    fetch(`/api/calls/${encodeURIComponent(runId)}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setData)
      .catch((e) => setError(String(e)));
  }, [runId]);

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <button className="close" onClick={onClose} aria-label="Close">×</button>
        {error ? <p className="muted">Could not load call: {error}</p> : null}
        {!data && !error ? <p className="muted">Loading…</p> : null}
        {data ? (
          <React.Fragment>
            <h2>{data.result.termination_reason}</h2>
            <p className="muted" style={{ marginTop: 0 }}>
              <code className="ver">{data.result.version}</code>
              {data.result.persona_id ? ` · ${data.result.persona_id}` : ""}
              {data.result.lead_id ? ` · lead ${data.result.lead_id}` : ""}
            </p>

            <div className="decisions">
              <strong>Decisions made</strong>
              {(data.result.audit_log || []).length === 0 ? (
                <div className="decision muted">No decision events recorded.</div>
              ) : (
                (data.result.audit_log || []).map((d, i) => (
                  <div className="decision" key={i}>
                    <span className="kind">{d.type}</span> — {describeDecision(d)}
                  </div>
                ))
              )}
            </div>

            <strong>Transcript</strong>
            {data.transcript.map((t, i) => (
              <div className="turn" key={i}>
                <div className={`role ${t.role}`}>{t.role === "agent" ? "Hallie" : "Prospect"}</div>
                <div>{t.text}</div>
                {t.voice && t.voice.interrupted ? <div className="muted" style={{ fontSize: 12 }}>(interrupted by barge-in)</div> : null}
              </div>
            ))}
          </React.Fragment>
        ) : null}
      </div>
    </div>
  );
}

function App() {
  const [kpis, setKpis] = useState(null);
  const [calls, setCalls] = useState([]);
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      fetch("/api/kpis").then((r) => r.json()),
      fetch("/api/calls").then((r) => r.json()),
    ])
      .then(([k, c]) => { setKpis(k); setCalls(c.calls || []); })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  return (
    <div className="wrap">
      <header className="masthead">
        <h1>Sales Agent KPIs</h1>
        <span className="sub">Nerdy autonomous voice sales agent — observability</span>
        <button className="refresh" onClick={load}>{loading ? "Refreshing…" : "↻ Refresh"}</button>
      </header>

      <OverallKpis k={kpis && kpis.overall} />

      {kpis && kpis.by_version && kpis.by_version.length > 1 ? (
        <React.Fragment>
          <div className="section-title">By agent version (recursive-improvement view)</div>
          <p className="muted" style={{ marginTop: -6 }}>
            Each version is the content hash of (system prompt + KB + playbook). Compare
            rows to read a before/after improvement loop.
          </p>
          <VersionTable rows={kpis.by_version} />
        </React.Fragment>
      ) : null}

      <div className="section-title">Calls</div>
      <p className="muted" style={{ marginTop: -6 }}>Click a call to see its transcript and the decisions the agent made.</p>
      <CallsTable calls={calls} onSelect={setSelected} />

      {selected ? <CallDrawer runId={selected} onClose={() => setSelected(null)} /> : null}
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
