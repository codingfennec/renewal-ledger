import React, { useState } from "react";

const FIELDS = [
  { key: "title", label: "Title", required: true },
  { key: "due_date", label: "Due date", required: true },
  { key: "recurrence", label: "Recurrence" },
  { key: "lead_days", label: "Lead days" },
  { key: "cost", label: "Cost" },
  { key: "kind", label: "Kind" },
  { key: "owner", label: "Owner" },
  { key: "status", label: "Status" },
  { key: "space_id", label: "Space" },
  { key: "evidence_required", label: "Evidence required" },
];

const HORIZONS = [
  { value: 30, label: "Next 30 days" },
  { value: 90, label: "Next 90 days" },
  { value: 180, label: "Next 180 days" },
  { value: 365, label: "Next year" },
];

export default function ImportExport({ canWrite = true, onChanged }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState({});
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [horizon, setHorizon] = useState(90);

  async function handleFile(selected) {
    setFile(selected);
    setPreview(null);
    setMapping({});
    setResult(null);
    setError(null);
    if (!selected) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", selected);
      const res = await fetch("/api/import/preview", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setPreview(data);
      setMapping(data.suggested_mapping);
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  async function runImport() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("mapping_json", JSON.stringify(mapping));
      const res = await fetch("/api/import/obligations", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setResult(data);
      if (onChanged) onChanged();
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="io-panel">
      {canWrite && (
        <div className="io-block">
          <h3 className="io-subtitle">Import obligations from CSV</h3>
          <p className="muted card-note">
            Upload a CSV — column names are matched automatically (title, due date,
            recurrence, lead days, cost, status…). Adjust the mapping below if needed.
            Bad rows are reported, never silently dropped.
          </p>
          <label className="io-file">
            <span className="btn ghost">Choose CSV file</span>
            <input type="file" accept=".csv,text/csv"
              onChange={(e) => handleFile(e.target.files[0])} />
            {file && <span className="io-filename">{file.name}</span>}
          </label>
          {busy && !preview && <p className="muted">Reading file…</p>}
          {error && <div className="error-box">{error}</div>}
          {preview && (
            <>
              <div className="io-mapping">
                {FIELDS.map((f) => (
                  <label className="field" key={f.key}>
                    <span>
                      {f.label}
                      {f.required ? " *" : ""}
                    </span>
                    <select
                      value={mapping[f.key] ?? ""}
                      onChange={(e) => setMapping((m) => ({ ...m, [f.key]: e.target.value || null }))}
                    >
                      <option value="">— not mapped —</option>
                      {preview.columns.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
              {preview.sample_rows.length > 0 && (
                <p className="muted small">
                  Sample row 1: {preview.sample_rows[0].title || preview.columns[0]} …{" "}
                  {Object.values(preview.sample_rows[0]).slice(1, 4).join(" · ")}
                </p>
              )}
              <button type="button" className="btn" onClick={runImport} disabled={busy}>
                {busy ? "Importing…" : "Import rows"}
              </button>
            </>
          )}
          {result && (
            <div className="io-result">
              <p className="io-summary">
                <span className="badge io-ok">{result.imported} imported</span>{" "}
                <span className={`badge ${result.rejected ? "io-bad" : ""}`}>
                  {result.rejected} rejected
                </span>
              </p>
              {result.errors.length > 0 && (
                <table className="ledger io-errors">
                  <thead>
                    <tr><th>Row</th><th>Field</th><th>Value</th><th>Error</th></tr>
                  </thead>
                  <tbody>
                    {result.errors.map((e, i) => (
                      <tr key={i}>
                        <td>{e.row}</td>
                        <td>{e.field}</td>
                        <td className="io-cell-value">{e.value || "—"} </td>
                        <td>{e.error}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
        </div>
      )}
      <div className="io-block">
        <h3 className="io-subtitle">Export</h3>
        <p className="muted card-note">
          Download upcoming deadlines as an ICS calendar (all-day events, DTSTART on the
          due date, DTEND the next day) or the full ledger as a CSV report.
        </p>
        <div className="io-export-row">
          <label className="field">
            <span>Calendar horizon</span>
            <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
              {HORIZONS.map((h) => (
                <option key={h.value} value={h.value}>{h.label}</option>
              ))}
            </select>
          </label>
          <a className="btn" href={`/api/export/ics?days=${horizon}`} download>
            Download ICS
          </a>
          <a className="btn ghost" href="/api/export/csv" download>Download CSV report</a>
        </div>
      </div>
    </div>
  );
}