import React, { useEffect, useState } from "react";

const ACTION_LABELS = {
  created: "Created",
  status_changed: "Status changed",
  superseded: "Superseded",
  updated: "Updated",
  evidence_added: "Evidence attached",
};

function formatWhen(iso) {
  if (!iso) return "";
  // SQLite datetime('now') gives "YYYY-MM-DD HH:MM:SS" in UTC.
  const d = new Date(iso.includes("T") ? iso : `${iso.replace(" ", "T")}Z`);
  return isNaN(d) ? iso : d.toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

export default function EventLog({ obligationId }) {
  const [open, setOpen] = useState(false);
  const [events, setEvents] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || events) return;
    fetch(`/api/obligations/${obligationId}/events`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(setEvents)
      .catch((err) => setError(String(err.message || err)));
  }, [open, events, obligationId]);

  return (
    <details className="event-log" onToggle={(e) => e.target.open && setOpen(true)}>
      <summary>Audit trail</summary>
      {error && <div className="error-box form-error">{error}</div>}
      {events && !events.length && <p className="muted small">No events recorded.</p>}
      {events && events.length > 0 && (
        <ol className="event-list">
          {events.map((ev) => (
            <li key={ev.id} className="event-row">
              <span className="event-when">{formatWhen(ev.created_at)}</span>
              <span className="event-action">{ACTION_LABELS[ev.action] || ev.action}</span>
              {ev.from_status && ev.from_status !== ev.to_status && (
                <span className="event-transition">{ev.from_status} → {ev.to_status}</span>
              )}
              <span className="event-actor">{ev.actor}</span>
              {ev.reason && <span className="event-reason">{ev.reason}</span>}
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}