import React, { useEffect, useState } from "react";

const ROLE_LABELS = { owner: "Owner", staff: "Staff", viewer: "Viewer" };

function AuthCard({ onSignedIn }) {
  const [mode, setMode] = useState("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("staff");
  const [spaceId, setSpaceId] = useState(1);
  const [spaces, setSpaces] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/spaces").then((r) => r.json()).then(setSpaces).catch(() => setSpaces([]));
  }, []);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body = { username, password };
    if (mode === "signup") {
      body.role = role;
      if (role !== "owner") body.space_id = Number(spaceId);
    }
    try {
      const res = await fetch(`/api/auth/${mode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      onSignedIn(data);
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-card">
      <h2>Sign in</h2>
      <p className="muted card-note">
        Your obligations, contracts and notices — sealed per space.
      </p>
      <div className="auth-tabs" role="tablist">
        <button type="button" role="tab" aria-selected={mode === "login"}
          className={`tab ${mode === "login" ? "active" : ""}`} onClick={() => setMode("login")}>
          Log in
        </button>
        <button type="button" role="tab" aria-selected={mode === "signup"}
          className={`tab ${mode === "signup" ? "active" : ""}`} onClick={() => setMode("signup")}>
          Create account
        </button>
      </div>
      <form className="auth-form" onSubmit={submit}>
        <label className="field wide">
          <span>Username</span>
          <input required value={username} onChange={(e) => setUsername(e.target.value)}
            autoComplete="username" placeholder="e.g. anas" />
        </label>
        <label className="field wide">
          <span>Password</span>
          <input required type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            minLength={mode === "signup" ? 8 : undefined}
            placeholder={mode === "signup" ? "At least 8 characters" : ""} />
        </label>
        {mode === "signup" && (
          <>
            <label className="field">
              <span>Role</span>
              <select value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="staff">Staff — manage a space</option>
                <option value="viewer">Viewer — read only</option>
                <option value="owner">Owner — all spaces</option>
              </select>
            </label>
            {role !== "owner" && (
              <label className="field">
                <span>Space</span>
                <select value={spaceId} onChange={(e) => setSpaceId(e.target.value)}>
                  {spaces.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </label>
            )}
          </>
        )}
        <button type="submit" className="btn" disabled={busy}>
          {busy ? "Working…" : mode === "login" ? "Log in" : "Create account"}
        </button>
        {error && <div className="error-box form-error">{error}</div>}
      </form>
    </div>
  );
}

export default function AuthGate({ children }) {
  const [state, setState] = useState({ loading: true });

  useEffect(() => {
    fetch("/api/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((user) => setState({ loading: false, user }))
      .catch(() => setState({ loading: false, user: null }));
  }, []);

  if (state.loading) return <p className="muted">Checking your session…</p>;
  if (!state.user) return <AuthCard onSignedIn={setState} />;
  return children(state.user);
}

export function UserBadge({ user, onSignedOut }) {
  const [busy, setBusy] = useState(false);
  async function logout() {
    setBusy(true);
    await fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    onSignedOut();
  }
  return (
    <span className="user-badge">
      <span className="badge role-badge" title={`Signed in as ${user.username}`}>
        {user.username} · {ROLE_LABELS[user.role] || user.role}
      </span>
      <button type="button" className="btn ghost small" onClick={logout} disabled={busy}>
        Sign out
      </button>
    </span>
  );
}
