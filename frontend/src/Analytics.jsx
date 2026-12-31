import React, { useEffect, useMemo, useState } from "react";

const BAND_TONE = { critical: "tier-overdue", high: "tier-7", medium: "tier-30", low: "tier-60" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function fmtCents(cents) {
  return (cents / 100).toLocaleString(undefined, { style: "currency", currency: "EUR" });
}

function monthLabel(key) {
  const [y, m] = key.split("-");
  return `${MONTHS[Number(m) - 1]} ${y.slice(2)}`;
}

function useOverview() {
  const [state, setState] = useState({ loading: true });
  useEffect(() => {
    let alive = true;
    fetch("/api/analytics/overview")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data) => alive && setState({ loading: false, data }))
      .catch((err) => alive && setState({ loading: false, error: String(err.message || err) }));
    return () => {
      alive = false;
    };
  }, []);
  return state;
}

function StatCards({ data }) {
  const c = data.completion;
  const cards = [
    { label: "Completion rate", value: `${c.rate_pct}%`, note: `${c.completed} of ${c.total} done` },
    { label: "Oldest stall", value: `${c.max_stall_days}d`, note: "since last logged activity" },
    { label: "12-mo cost forecast", value: fmtCents(data.forecast.total_cents), note: "live obligations only" },
    { label: "At-risk obligations", value: String(data.risk.filter((r) => r.score >= 50).length), note: "high or critical band" },
  ];
  return (
    <div className="an-stats">
      {cards.map((s) => (
        <div key={s.label} className="stat" title={s.note}>
          <div className="label">{s.label}</div>
          <div className="value">{s.value}</div>
          <div className="note">{s.note}</div>
        </div>
      ))}
    </div>
  );
}

function RiskList({ risk }) {
  const [sort, setSort] = useState("score");
  const sorted = useMemo(() => {
    const rows = [...risk];
    if (sort === "due") rows.sort((a, b) => a.due_date.localeCompare(b.due_date));
    else if (sort === "cost") rows.sort((a, b) => b.cost_cents - a.cost_cents);
    else rows.sort((a, b) => b.score - a.score);
    return rows;
  }, [risk, sort]);

  if (!risk.length) return <p className="muted">Nothing unfinished — the ledger is all clear.</p>;

  return (
    <div className="risk-panel">
      <label className="field">
        <span>Sort by</span>
        <select value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="score">Lapse risk</option>
          <option value="due">Due date</option>
          <option value="cost">Cost</option>
        </select>
      </label>
      <ul className="risk-list">
        {sorted.map((r) => (
          <li key={r.obligation_id} className={`risk-row ${BAND_TONE[r.band]}`}>
            <div className="risk-head">
              <span className="risk-title">{r.title}</span>
              <span className={`badge risk-band`}>{r.band}</span>
            </div>
            <div className="risk-bar" title={`Lapse risk ${r.score}/100`}>
              <div className="risk-bar-fill" style={{ width: `${r.score}%` }} />
            </div>
            <p className="risk-meta">
              due {r.due_date} · {r.days_remaining < 0 ? `${-r.days_remaining}d overdue` : `${r.days_remaining}d left`}
              {" · "}{fmtCents(r.cost_cents)}
              {r.factors.length ? ` — ${r.factors.join(", ")}` : ""}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function DensityCalendar({ density }) {
  const max = Math.max(1, ...density.map((d) => d.count));
  return (
    <div className="density-grid">
      {density.map((d) => {
        const intensity = d.count / max;
        const filled = d.count > 0;
        return (
          <div
            key={d.month}
            className="density-cell"
            style={filled ? { background: `rgba(31, 111, 84, ${0.1 + 0.8 * intensity})`,
                              color: intensity > 0.55 ? "#fff" : "var(--ink)" } : undefined}
            title={`${monthLabel(d.month)}: ${d.count} deadline${d.count === 1 ? "" : "s"}`}
          >
            <span className="density-month">{monthLabel(d.month)}</span>
            <span className="density-count">{d.count}</span>
          </div>
        );
      })}
    </div>
  );
}

function ForecastChart({ forecast }) {
  const max = Math.max(1, ...forecast.months.map((m) => m.cents));
  return (
    <div>
      <div className="forecast-bars">
        {forecast.months.map((m) => {
          const [y, mo] = m.month.split("-");
          return (
            <div key={m.month} className="forecast-col" title={`${monthLabel(m.month)}: ${fmtCents(m.cents)}`}>
              <div className="forecast-bar" style={{ height: `${Math.max(2, (m.cents / max) * 100)}%` }} />
              <span className="forecast-month">{MONTHS[Number(mo) - 1]}<span className="yr"> {y.slice(2)}</span></span>
            </div>
          );
        })}
      </div>
      <p className="muted forecast-total">
        Projected spend over the next 12 months: <strong>{fmtCents(forecast.total_cents)}</strong>
      </p>
    </div>
  );
}

export default function Analytics() {
  const state = useOverview();
  if (state.loading) return <p className="muted">Crunching the ledger…</p>;
  if (state.error) return <div className="error-box">Analytics unavailable: {state.error}</div>;

  const { data } = state;
  const stalled = data.completion.stalled.slice(0, 3);

  return (
    <div className="analytics">
      <StatCards data={data} />
      <section className="an-block">
        <h3 className="an-title">Lapse risk</h3>
        <p className="muted an-note">Score blends urgency, status and missing evidence (0–100).</p>
        <RiskList risk={data.risk} />
      </section>
      <section className="an-block">
        <h3 className="an-title">Deadline density</h3>
        <p className="muted an-note">Recurring deadlines per month, projected through the recurrence engine.</p>
        <DensityCalendar density={data.density} />
      </section>
      <section className="an-block">
        <h3 className="an-title">12-month cost forecast</h3>
        <p className="muted an-note">Recurring costs summed per month for active, blocked and deferred obligations.</p>
        <ForecastChart forecast={data.forecast} />
      </section>
      {stalled.length > 0 && (
        <section className="an-block">
          <h3 className="an-title">Stale obligations</h3>
          <ul className="stall-list">
            {stalled.map((s) => (
              <li key={s.obligation_id}>
                <span>{s.title}</span>
                <span className="badge stall-badge">{s.stall_days}d idle</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}