import { useCallback, useEffect, useState } from "react";

const TONE = {
  overdue: "tier-overdue",
  "T-7": "tier-7",
  "T-30": "tier-30",
  "T-60": "tier-60",
  scheduled: "tier-scheduled",
};
const TIER_ORDER = ["overdue", "T-7", "T-30", "T-60", "scheduled"];
const TIER_LABELS = {
  overdue: "Overdue — act today",
  "T-7": "Due within 7 days",
  "T-30": "Due within 30 days",
  "T-60": "Due within 60 days",
  scheduled: "Scheduled",
};
const KINDS = ["insurance", "document", "software", "business", "subscription", "other"];
const BASES = [
  { value: "calendar", label: "Calendar days" },
  { value: "business", label: "Business days" },
];

function formatDate(iso) {
  if (!iso) return "—";
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function money(cents) {
  return cents ? `$${(cents / 100).toFixed(2)}` : "—";
}

function ObligationRow({ o, onPatch }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function startEdit() {
    setDraft({
      title: o.title,
      lead_days: o.lead_days,
      notice_basis: o.notice_basis,
      due_date: o.due_date,
      owner: o.owner,
    });
    setError("");
    setEditing(true);
  }

  async function save() {
    setBusy(true);
    setError("");
    try {
      const res = await fetch(`/api/obligations/${o.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(draft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setEditing(false);
      await onPatch();
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className={`notice ${TONE[o.tier]}`}>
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
          <dd>{o.lead_days}d {o.notice_basis === "business" ? "business" : "calendar"}</dd>
        </div>
        <div>
          <dt>Cost</dt>
          <dd>{money(o.cost_cents)}</dd>
        </div>
      </dl>
      <p className="notice-action">
        {o.tier_action} · {o.recurrence} · {o.owner || "unassigned"}
        {o.evidence_required ? " · evidence required" : ""}
      </p>
      {editing ? (
        <div className="row-edit">
          <label className="field">
            <span>Title</span>
            <input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
          </label>
          <label className="field">
            <span>Due</span>
            <input type="date" value={draft.due_date} onChange={(e) => setDraft({ ...draft, due_date: e.target.value })} />
          </label>
          <label className="field">
            <span>Lead (days)</span>
            <input type="number" min="0" value={draft.lead_days} onChange={(e) => setDraft({ ...draft, lead_days: Number(e.target.value) })} />
          </label>
          <label className="field">
            <span>Basis</span>
            <select value={draft.notice_basis} onChange={(e) => setDraft({ ...draft, notice_basis: e.target.value })}>
              {BASES.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Owner</span>
            <input value={draft.owner} onChange={(e) => setDraft({ ...draft, owner: e.target.value })} />
          </label>
          {error && <div className="error-box">{error}</div>}
          <div className="row-edit-actions">
            <button type="button" className="btn" disabled={busy} onClick={save}>
              {busy ? "Saving…" : "Save"}
            </button>
            <button type="button" className="btn ghost" disabled={busy} onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" className="btn ghost row-edit-btn" onClick={startEdit}>
          Edit
        </button>
      )}
    </li>
  );
}

function ObligationForm({ spaces, onCreated }) {
  const [form, setForm] = useState({
    space_id: spaces[0]?.id ?? 1,
    title: "",
    kind: "insurance",
    recurrence: "annual",
    lead_days: 30,
    notice_basis: "calendar",
    due_date: "",
    owner: "",
    cost_cents: 0,
    evidence_required: false,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  async function submit(e) {
    e.preventDefault();
    if (!form.title.trim()) return setError("Title is required.");
    if (!form.due_date) return setError("Due date is required.");
    setBusy(true);
    setError("");
    try {
      const res = await fetch("/api/obligations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...form, cost_cents: Math.round(Number(form.cost_cents) * 100) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setForm((f) => ({ ...f, title: "", due_date: "", cost_cents: 0 }));
      await onCreated();
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="obligation-form" onSubmit={submit}>
      <label className="field">
        <span>Space</span>
        <select value={form.space_id} onChange={(e) => set("space_id", Number(e.target.value))}>
          {spaces.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </label>
      <label className="field grow">
        <span>Title</span>
        <input placeholder="e.g. Car insurance renewal" value={form.title} onChange={(e) => set("title", e.target.value)} />
      </label>
      <label className="field">
        <span>Kind</span>
        <select value={form.kind} onChange={(e) => set("kind", e.target.value)}>
          {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
      </label>
      <label className="field">
        <span>Recurrence</span>
        <select value={form.recurrence} onChange={(e) => set("recurrence", e.target.value)}>
          <option value="weekly">Weekly</option>
          <option value="monthly">Monthly</option>
          <option value="quarterly">Quarterly</option>
          <option value="annual">Annual</option>
          <option value="month-end:monthly">Month-end</option>
          <option value="monthly:3rd:monday">3rd Monday</option>
        </select>
      </label>
      <label className="field">
        <span>Due date</span>
        <input type="date" value={form.due_date} onChange={(e) => set("due_date", e.target.value)} />
      </label>
      <label className="field">
        <span>Lead (days)</span>
        <input type="number" min="0" value={form.lead_days} onChange={(e) => set("lead_days", Number(e.target.value))} />
      </label>
      <label className="field">
        <span>Basis</span>
        <select value={form.notice_basis} onChange={(e) => set("notice_basis", e.target.value)}>
          {BASES.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
        </select>
      </label>
      <label className="field">
        <span>Owner</span>
        <input placeholder="who acts on it" value={form.owner} onChange={(e) => set("owner", e.target.value)} />
      </label>
      <label className="field">
        <span>Cost</span>
        <input type="number" min="0" step="0.01" value={form.cost_cents / 100} onChange={(e) => set("cost_cents", e.target.value)} />
      </label>
      <label className="field check">
        <input type="checkbox" checked={form.evidence_required} onChange={(e) => set("evidence_required", e.target.checked)} />
        <span>Evidence required</span>
      </label>
      {error && <div className="error-box form-error">{error}</div>}
      <button type="submit" className="btn" disabled={busy}>
        {busy ? "Adding…" : "Add obligation"}
      </button>
    </form>
  );
}

export default function Timeline() {
  const [obligations, setObligations] = useState(null);
  const [spaces, setSpaces] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const [obRes, spRes] = await Promise.all([
        fetch("/api/obligations"),
        fetch("/api/spaces"),
      ]);
      if (!obRes.ok) throw new Error(`HTTP ${obRes.status}`);
      setObligations(await obRes.json());
      setSpaces(spRes.ok ? await spRes.json() : []);
      setError("");
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <p className="muted">Loading the timeline…</p>;
  if (error && !obligations) return <div className="error-box">Could not load obligations: {error}</div>;

  const groups = TIER_ORDER.map((key) => ({
    key,
    items: obligations.filter((o) => o.tier === key),
  })).filter((g) => g.items.length > 0);

  return (
    <div className="timeline">
      <ObligationForm spaces={spaces.length ? spaces : [{ id: 1, name: "Home" }]} onCreated={load} />
      {error && <div className="error-box">{error}</div>}
      {!groups.length && <p className="muted">No obligations yet — add one above.</p>}
      {groups.map((g) => (
        <section key={g.key} className={`timeline-group ${TONE[g.key]}`}>
          <h3 className="timeline-group-title">{TIER_LABELS[g.key]}</h3>
          <ul className="notice-list">
            {g.items.map((o) => (
              <ObligationRow key={o.id} o={o} onPatch={load} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
