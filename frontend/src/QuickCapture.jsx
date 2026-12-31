import React, { useEffect, useRef, useState } from "react";

const RULE_PRESETS = [
  { value: "monthly", label: "Monthly" },
  { value: "quarterly", label: "Quarterly" },
  { value: "annual", label: "Annual" },
  { value: "month-end:monthly", label: "Month-end" },
  { value: "monthly:3rd:monday", label: "3rd Monday" },
];

function isoPlusDays(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function useSubmit(onCreated) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function create(body) {
    setBusy(true);
    setError("");
    try {
      const res = await fetch("/api/obligations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      onCreated(data);
      return true;
    } catch (err) {
      setError(String(err.message || err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return { busy, error, create };
}

/** Full form — every field, for deliberate entry. */
function ObligationForm({ spaces, onCreated, userSpaceId }) {
  const [form, setForm] = useState({
    space_id: userSpaceId ?? 1,
    title: "",
    kind: "other",
    owner: "",
    cost_cents: 0,
    recurrence: "annual",
    lead_days: 30,
    notice_basis: "calendar",
    evidence_required: false,
    due_date: "",
  });
  const { busy, error, create } = useSubmit(onCreated);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  async function submit(e) {
    e.preventDefault();
    const ok = await create({ ...form, cost_cents: Number(form.cost_cents) || 0, lead_days: Number(form.lead_days) || 0 });
    if (ok) setForm((f) => ({ ...f, title: "", due_date: "" }));
  }

  return (
    <form className="obl-form" onSubmit={submit}>
      <label className="field">
        <span>Space</span>
        <select value={form.space_id} onChange={(e) => set("space_id", Number(e.target.value))}>
          {(userSpaceId ? spaces.filter((s) => s.id === userSpaceId) : spaces).map((s) => (
            <option key={s.id} value={s.id}>{s.name}</option>
          ))}
        </select>
      </label>
      <label className="field wide">
        <span>Title</span>
        <input required value={form.title} onChange={(e) => set("title", e.target.value)}
          placeholder="e.g. Car insurance renewal" />
      </label>
      <label className="field">
        <span>Due date</span>
        <input required type="date" value={form.due_date} onChange={(e) => set("due_date", e.target.value)} />
      </label>
      <label className="field">
        <span>Recurrence</span>
        <select value={form.recurrence} onChange={(e) => set("recurrence", e.target.value)}>
          {RULE_PRESETS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
        </select>
      </label>
      <label className="field">
        <span>Lead time (days)</span>
        <input type="number" min="0" value={form.lead_days} onChange={(e) => set("lead_days", e.target.value)} />
      </label>
      <label className="field">
        <span>Notice basis</span>
        <select value={form.notice_basis} onChange={(e) => set("notice_basis", e.target.value)}>
          <option value="calendar">Calendar days</option>
          <option value="business">Business days</option>
        </select>
      </label>
      <label className="field">
        <span>Cost (cents)</span>
        <input type="number" min="0" value={form.cost_cents} onChange={(e) => set("cost_cents", e.target.value)} />
      </label>
      <label className="field">
        <span>Owner</span>
        <input value={form.owner} onChange={(e) => set("owner", e.target.value)} placeholder="Who is on it" />
      </label>
      <label className="field checkbox">
        <input type="checkbox" checked={form.evidence_required}
          onChange={(e) => set("evidence_required", e.target.checked)} />
        <span>Evidence required to close</span>
      </label>
      <button type="submit" className="btn" disabled={busy}>
        {busy ? "Saving…" : "Add obligation"}
      </button>
      {error && <div className="error-box form-error">{error}</div>}
    </form>
  );
}

/**
 * Quick capture: one tap opens a two-field panel (title + due date) with
 * sensible defaults — annual recurrence, 30-day calendar lead. The full form
 * stays one tap away behind "More options". Capture is two taps end to end.
 */
export default function QuickCapture({ spaces, onCreated, userSpaceId }) {
  const [open, setOpen] = useState(false);
  const [more, setMore] = useState(false);
  const [title, setTitle] = useState("");
  const [due, setDue] = useState(() => isoPlusDays(30));
  const titleRef = useRef(null);
  const { busy, error, create } = useSubmit(onCreated);

  useEffect(() => {
    if (open && titleRef.current) titleRef.current.focus();
  }, [open]);

  async function submit(e) {
    e.preventDefault();
    const ok = await create({
      space_id: userSpaceId ?? 1,
      title,
      kind: "other",
      recurrence: "annual",
      lead_days: 30,
      notice_basis: "calendar",
      evidence_required: false,
      cost_cents: 0,
      owner: "",
      due_date: due,
    });
    if (ok) {
      setTitle("");
      setDue(isoPlusDays(30));
      setOpen(false);
      setMore(false);
    }
  }

  if (!open) {
    return (
      <div className="quick-capture">
        <button type="button" className="btn quick-open" onClick={() => setOpen(true)}>
          + Quick capture
        </button>
        <p className="muted quick-hint">Annual renewal, notice 30 days out — two taps.</p>
      </div>
    );
  }

  return (
    <div className="quick-capture">
      <form className="obl-form quick-panel" onSubmit={submit}>
        <label className="field wide">
          <span>What expires?</span>
          <input ref={titleRef} required value={title} onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Car insurance renewal" />
        </label>
        <label className="field">
          <span>Due date</span>
          <input required type="date" value={due} onChange={(e) => setDue(e.target.value)} />
        </label>
        <div className="quick-actions">
          <button type="submit" className="btn" disabled={busy}>
            {busy ? "Saving…" : "Add to ledger"}
          </button>
          <button type="button" className="btn ghost" onClick={() => setOpen(false)}>Cancel</button>
        </div>
        {error && <div className="error-box form-error">{error}</div>}
        <button type="button" className="quick-more" onClick={() => setMore((m) => !m)}>
          {more ? "▾ Fewer options" : "▸ More options"}
        </button>
      </form>
      {more && (
        <ObligationForm spaces={spaces}
          onCreated={(o) => { onCreated(o); setOpen(false); setMore(false); }}
          userSpaceId={userSpaceId} />
      )}
    </div>
  );
}