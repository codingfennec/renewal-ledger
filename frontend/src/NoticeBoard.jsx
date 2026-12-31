import React, { useEffect, useState } from "react";

const TONE = {
  overdue: "tier-overdue",
  "T-7": "tier-7",
  "T-30": "tier-30",
  "T-60": "tier-60",
  scheduled: "tier-scheduled",
};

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
