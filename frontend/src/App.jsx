import React, { useEffect, useState } from "react";

function HealthPanel() {
  const [state, setState] = useState({ loading: true });

  useEffect(() => {
    let alive = true;
    fetch("/api/health")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data) => alive && setState({ loading: false, data }))
      .catch((err) => alive && setState({ loading: false, error: String(err) }));
    return () => {
      alive = false;
    };
  }, []);

  if (state.loading) return <p className="muted">Checking the ledger…</p>;
  if (state.error) return <div className="error-box">Backend unreachable: {state.error}</div>;

  const d = state.data;
  return (
    <>
      <p>
        <span className={`pill ${d.status === "ok" ? "" : "bad"}`}>
          <span className="dot" />
          {d.status === "ok" ? "API healthy" : "API degraded"}
        </span>
      </p>
      <div className="health-grid">
        <div className="stat">
          <div className="label">Service</div>
          <div className="value">{d.service}</div>
        </div>
        <div className="stat">
          <div className="label">Version</div>
          <div className="value">{d.version}</div>
        </div>
        <div className="stat">
          <div className="label">Spaces</div>
          <div className="value">{d.spaces}</div>
        </div>
        <div className="stat">
          <div className="label">Obligations</div>
          <div className="value">{d.obligations}</div>
        </div>
      </div>
    </>
  );
}

function Obligations() {
  const [state, setState] = useState({ loading: true });

  useEffect(() => {
    let alive = true;
    fetch("/api/obligations")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((rows) => alive && setState({ loading: false, rows }))
      .catch((err) => alive && setState({ loading: false, error: String(err) }));
    return () => {
      alive = false;
    };
  }, []);

  if (state.loading) return <p className="muted">Loading obligations…</p>;
  if (state.error) return <div className="error-box">Could not load obligations: {state.error}</div>;
  if (!state.rows.length) return <p className="muted">No obligations yet.</p>;

  return (
    <table className="ledger">
      <thead>
        <tr>
          <th>Obligation</th>
          <th>Kind</th>
          <th>Due</th>
          <th>Lead</th>
        </tr>
      </thead>
      <tbody>
        {state.rows.map((o) => (
          <tr key={o.id}>
            <td>{o.title}</td>
            <td>{o.kind}</td>
            <td>{o.due_date}</td>
            <td>{o.lead_days} days</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const RULE_PRESETS = [
  { value: "monthly", label: "Monthly (same day)" },
  { value: "quarterly", label: "Quarterly" },
  { value: "annual", label: "Annual" },
  { value: "month-end:monthly", label: "Month-end" },
  { value: "monthly:3rd:monday", label: "3rd Monday" },
  { value: "quarterly:2nd:friday", label: "2nd Friday of quarter end" },
  { value: "annual:1st:tuesday", label: "1st Tuesday of year" },
];

function RecurrencePreview() {
  const [rule, setRule] = useState("monthly:3rd:monday");
  const [fromDate, setFromDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [state, setState] = useState({ loading: false });

  async function compute() {
    setState({ loading: true });
    try {
      const res = await fetch("/api/recurrence/next", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rule, from_date: fromDate, count: 5 }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setState({ loading: false, dates: data.dates });
    } catch (err) {
      setState({ loading: false, error: String(err.message || err) });
    }
  }

  return (
    <div className="recurrence">
      <label className="field">
        <span>Rule</span>
        <select value={rule} onChange={(e) => setRule(e.target.value)}>
          {RULE_PRESETS.map((p) => (
            <option key={p.value} value={p.value}>{p.label}</option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>From</span>
        <input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
      </label>
      <button type="button" className="btn" onClick={compute}>Next 5 dates</button>
      {state.loading && <p className="muted">Computing…</p>}
      {state.error && <div className="error-box">{state.error}</div>}
      {state.dates && (
        <ul className="date-list">
          {state.dates.map((d) => (
            <li key={d}>{new Date(d + "T00:00:00").toLocaleDateString(undefined, { weekday: "short", year: "numeric", month: "short", day: "numeric" })}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function App() {
  return (
    <>
      <header className="topbar">
        <div className="wordmark">
          <span className="mark" /> Renewal Ledger
        </div>
        <span className="tag">Obligations &amp; renewals</span>
      </header>
      <main>
        <h1>Dashboard</h1>
        <p className="lede">Live view of the renewal engine: API health and upcoming obligations.</p>
        <section className="card">
          <h2 style={{ marginTop: 0, fontFamily: "var(--font-display)", fontSize: 20 }}>
            System health
          </h2>
          <HealthPanel />
        </section>
        <section className="card" style={{ marginTop: 16 }}>
          <h2 style={{ marginTop: 0, fontFamily: "var(--font-display)", fontSize: 20 }}>
            Upcoming obligations
          </h2>
          <Obligations />
        </section>
        <section className="card" style={{ marginTop: 16 }}>
          <h2 style={{ marginTop: 0, fontFamily: "var(--font-display)", fontSize: 20 }}>
            Recurrence preview
          </h2>
          <p className="muted" style={{ marginTop: 0 }}>
            See how the recurrence engine resolves a rule into concrete due dates.
          </p>
          <RecurrencePreview />
        </section>
      </main>
    </>
  );
}
