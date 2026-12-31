import React, { useEffect, useState } from "react";

const TONE = {
  overdue: "tier-overdue",
  "T-7": "tier-7",
  "T-30": "tier-30",
  "T-60": "tier-60",
  scheduled: "tier-scheduled",
};

function formatDate(iso) {
  if (!iso) return "—";
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function useGet(url) {
  const [state, setState] = useState({ loading: true });
  useEffect(() => {
    let alive = true;
    fetch(url)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data) => alive && setState({ loading: false, data }))
      .catch((err) => alive && setState({ loading: false, error: String(err) }));
    return () => {
      alive = false;
    };
  }, [url]);
  return state;
}

export function NoticeLadder() {
  const state = useGet("/api/notice/ladder");
  if (state.loading) return <p className="muted">Loading the escalation ladder…</p>;
  if (state.error) return <div className="error-box">Ladder unavailable: {state.error}</div>;

  return (
    <div className="ladder">
      {state.data.tiers.map((t) => (
        <div key={t.key} className={`rung ${TONE[t.key]}`}>
          <div className="rung-head">
            <span className="rung-key">{t.label}</span>
            <span className="rung-count">{t.count}</span>
          </div>
          <p className="rung-action">{t.action}</p>
        </div>
      ))}
    </div>
  );
}

export function NoticeBoard() {
  const state = useGet("/api/obligations");
  if (state.loading) return <p className="muted">Loading notice windows…</p>;
  if (state.error) return <div className="error-box">Could not load obligations: {state.error}</div>;
  if (!state.data.length) return <p className="muted">No obligations yet.</p>;

  const sorted = [...state.data].sort((a, b) => a.days_to_due - b.days_to_due);

  return (
    <ul className="notice-list">
      {sorted.map((o) => (
        <li key={o.id} className={`notice ${TONE[o.tier]}`}>
          <div className="notice-top">
            <span className="notice-title">{o.title}</span>
            <span className="badge">{o.tier_label}</span>
          </div>
          <dl className="notice-meta">
            <div>
              <dt>Due</dt>
              <dd>{formatDate(o.due_date)}</dd>
            </div>
            <div>
              <dt>Notice by</dt>
              <dd>{formatDate(o.notice_date)}</dd>
            </div>
            <div>
              <dt>Lead</dt>
              <dd>
                {o.lead_days}d {o.notice_basis === "business" ? "business" : "calendar"}
              </dd>
            </div>
            <div>
              <dt>Days left</dt>
              <dd>{o.days_to_due}</dd>
            </div>
          </dl>
          <p className="notice-action">{o.tier_action}</p>
        </li>
      ))}
    </ul>
  );
}
