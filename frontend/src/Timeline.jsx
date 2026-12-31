import React, { useCallback, useEffect, useState } from "react";
import EventLog from "./EventLog";
import QuickCapture from "./QuickCapture";

const TIER_ORDER = ["overdue", "T-7", "T-30", "T-60", "scheduled"];
const TIER_LABELS = {
  overdue: "Overdue",
  "T-7": "Due within 7 days",
  "T-30": "Due within 30 days",
  "T-60": "Due within 60 days",
  scheduled: "Scheduled",
};
const TIER_TONE = {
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

function formatCost(cents) {
  if (!cents) return "—";
  return (cents / 100).toLocaleString(undefined, { style: "currency", currency: "EUR" });
}

function useObligations() {
  const [state, setState] = useState({ loading: true });
  const refresh = useCallback(() => {
    setState((s) => ({ ...s, loading: true }));
    fetch("/api/obligations")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data) => setState({ loading: false, data }))
      .catch((err) => setState({ loading: false, error: String(err) }));
  }, []);
  useEffect(refresh, [refresh]);
  return { ...state, refresh };
}

const STATUS_LABELS = {
  draft: "Draft",
  active: "Active",
  blocked: "Blocked",
  deferred: "Deferred (expiring)",
  completed: "Completed",
  superseded: "Superseded",
};

const EVIDENCE_KINDS = ["receipt", "document", "confirmation", "photo"];
const EVIDENCE_LABELS = { receipt: "Receipt", document: "Document", confirmation: "Confirmation", photo: "Photo" };

function EvidencePanel({ obligation, canWrite }) {
  const [items, setItems] = useState(null);
  const [kind, setKind] = useState("receipt");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch(`/api/obligations/${obligation.id}/evidence`)
      .then((r) => r.json())
      .then(setItems)
      .catch(() => setItems([]));
  }, [obligation.id]);

  async function add(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await fetch(`/api/obligations/${obligation.id}/evidence`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, label }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setItems((prev) => [...(prev || []), data]);
      setLabel("");
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  const count = items ? items.length : 0;
  const missing = obligation.evidence_required && count === 0 &&
    ["active", "blocked", "deferred"].includes(obligation.status);

  return (
    <div className="evidence-panel">
      <span className={`badge evidence-badge ${missing ? "evidence-missing" : ""}`}>
        {obligation.evidence_required
          ? (count ? `Evidence: ${count} ✓` : "Evidence required")
          : "Evidence optional"}
      </span>
      {canWrite && obligation.status !== "superseded" && (
        <form className="evidence-add" onSubmit={add}>
          <select aria-label="Evidence type" value={kind} onChange={(e) => setKind(e.target.value)}>
            {EVIDENCE_KINDS.map((k) => <option key={k} value={k}>{EVIDENCE_LABELS[k]}</option>)}
          </select>
          <input aria-label="Evidence label" value={label} onChange={(e) => setLabel(e.target.value)}
            placeholder="e.g. Renewal invoice #TN-2211" />
          <button type="submit" className="btn ghost small" disabled={busy || !label.trim()}>
            Attach
          </button>
        </form>
      )}
      {error && <div className="error-box form-error">{error}</div>}
    </div>
  );
}

function InlineEdit({ obligation, onSaved }) {
  const [open, setOpen] = useState(false);
  const [due, setDue] = useState(obligation.due_date);
  const [lead, setLead] = useState(obligation.lead_days);
  const [status, setStatus] = useState(obligation.status);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!open) {
    return (
      <button type="button" className="btn ghost small" onClick={() => setOpen(true)}>Edit</button>
    );
  }

  const statusChanged = status !== obligation.status;
  const options = [obligation.status, ...(obligation.next_statuses || [])];

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await fetch(`/api/obligations/${obligation.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ due_date: due, lead_days: Number(lead), status, reason }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      onSaved(data);
      setOpen(false);
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="obl-edit" onSubmit={save}>
      <label className="field">
        <span>Due</span>
        <input type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      </label>
      <label className="field">
        <span>Lead (days)</span>
        <input type="number" min="0" value={lead} onChange={(e) => setLead(e.target.value)} />
      </label>
      <label className="field">
        <span>Status</span>
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          {options.map((s) => (
            <option key={s} value={s}>{STATUS_LABELS[s] || s}</option>
          ))}
        </select>
      </label>
      {statusChanged && (
        <label className="field wide">
          <span>Reason for transition</span>
          <input required value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. Insurer quote pending" />
        </label>
      )}
      <div className="obl-edit-actions">
        <button type="submit" className="btn" disabled={busy || (statusChanged && !reason.trim())}>
          {busy ? "Saving…" : "Save"}
        </button>
        <button type="button" className="btn ghost" onClick={() => setOpen(false)}>Cancel</button>
      </div>
      {error && <div className="error-box form-error">{error}</div>}
    </form>
  );
}

function ObligationCard({ obligation, onChanged, canWrite }) {
  return (
    <li className={`notice ${TIER_TONE[obligation.tier]}`}>
      <div className="notice-top">
        <span className="notice-title">{obligation.title}</span>
        <span className="row-badges">
          <span className="badge status-badge">{STATUS_LABELS[obligation.status] || obligation.status}</span>
          <span className="badge">{obligation.tier_label}</span>
        </span>
      </div>
      <dl className="notice-meta">
        <div><dt>Due</dt><dd>{formatDate(obligation.due_date)}</dd></div>
        <div><dt>Notice by</dt><dd>{formatDate(obligation.notice_date)}</dd></div>
        <div><dt>Lead</dt><dd>{obligation.lead_days}d {obligation.notice_basis === "business" ? "business" : "calendar"}</dd></div>
        <div><dt>Cost</dt><dd>{formatCost(obligation.cost_cents)}</dd></div>
      </dl>
      <div className="notice-foot">
        <p className="notice-action">{obligation.tier_action}</p>
        {canWrite ? <InlineEdit obligation={obligation} onSaved={onChanged} />
                  : <span className="badge">read-only</span>}
      </div>
      <EvidencePanel obligation={obligation} canWrite={canWrite} />
      <EventLog obligationId={obligation.id} />
    </li>
  );
}

export default function Timeline({ canWrite = true, userSpaceId = null }) {
  const { loading, data, error, refresh } = useObligations();
  const [spaces, setSpaces] = useState([]);

  useEffect(() => {
    fetch("/api/spaces").then((r) => r.json()).then(setSpaces).catch(() => setSpaces([]));
  }, []);

  if (loading && !data) return <p className="muted">Loading the timeline…</p>;
  if (error) return <div className="error-box">Could not load obligations: {error}</div>;

  const groups = new Map(TIER_ORDER.map((t) => [t, []]));
  for (const o of data) {
    (groups.get(o.tier) || groups.get("scheduled")).push(o);
  }

  return (
    <div className="timeline">
      {canWrite && (
        <QuickCapture spaces={spaces} onCreated={refresh} userSpaceId={userSpaceId} />
      )}
      {TIER_ORDER.filter((t) => groups.get(t).length).map((tier) => (
        <section key={tier} className={`tier-group ${TIER_TONE[tier]}`}>
          <h3 className="tier-heading">
            {TIER_LABELS[tier]}
            <span className="tier-count">{groups.get(tier).length}</span>
          </h3>
          <ul className="notice-list">
            {groups.get(tier).map((o) => (
              <ObligationCard key={o.id} obligation={o} onChanged={refresh} canWrite={canWrite} />
            ))}
          </ul>
        </section>
      ))}
      {!data.length && (
        <p className="muted">No obligations yet{canWrite ? " — add one above." : "."}</p>
      )}
    </div>
  );
}
