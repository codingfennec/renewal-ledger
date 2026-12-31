import React, { useEffect, useState } from "react";
import AuthGate, { UserBadge } from "./AuthGate.jsx";
import { NoticeLadder } from "./NoticeBoard.jsx";
import Timeline from "./Timeline.jsx";
import ImportExport from "./ImportExport.jsx";
import Analytics from "./Analytics.jsx";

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
  const [timelineKey, setTimelineKey] = useState(0);
  return (
    <AuthGate>
      {(user, { signOut }) => (
        <>
          <header className="topbar">
            <div className="wordmark">
              <span className="mark" /> Renewal Ledger
            </div>
            <UserBadge user={user} onSignedOut={signOut} />
          </header>
          <main>
            <h1>Dashboard</h1>
            <p className="lede">
              Live view of the renewal engine{user.role === "viewer" ? " (read-only)" : ""}:
              API health and upcoming obligations.
            </p>
            <section className="card">
              <h2 style={{ marginTop: 0, fontFamily: "var(--font-display)", fontSize: 20 }}>
                System health
              </h2>
              <HealthPanel />
            </section>
            <section className="card" style={{ marginTop: 16 }}>
              <h2 className="card-title">Escalation ladder</h2>
              <p className="muted card-note">
                Tier counts across every obligation, most urgent first.
              </p>
              <NoticeLadder />
            </section>
            <section className="card" style={{ marginTop: 16 }}>
              <h2 className="card-title">Analytics</h2>
              <p className="card-note">
                Lapse-risk scores, deadline density, the 12-month cost forecast and
                completion health for every obligation in scope.
              </p>
              <Analytics />
            </section>
            <section className="card" style={{ marginTop: 16 }}>
              <h2 className="card-title">Obligation timeline</h2>
              <p className="card-note">
                Every obligation grouped by urgency tier, with its computed due date and
                notice deadline. Add or edit an obligation and the timeline refreshes.
              </p>
              <Timeline key={timelineKey} canWrite={user.role !== "viewer"}
                userSpaceId={user.role === "owner" ? null : user.space_id} />
            </section>
            <section className="card" style={{ marginTop: 16 }}>
              <h2 className="card-title">Import &amp; export</h2>
              <p className="card-note">
                Bulk-load obligations from a CSV spreadsheet, or take the ledger with you
                via calendar and report downloads.
              </p>
              <ImportExport canWrite={user.role !== "viewer"}
                onChanged={() => setTimelineKey((k) => k + 1)} />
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
      )}
    </AuthGate>
  );
}
