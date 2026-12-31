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
      </main>
    </>
  );
}
