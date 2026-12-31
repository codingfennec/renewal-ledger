CREATE TABLE spaces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO spaces (name) VALUES ('Home'), ('Demo Business');

CREATE TABLE obligations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    space_id INTEGER NOT NULL REFERENCES spaces(id),
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'other',
    owner TEXT NOT NULL DEFAULT '',
    cost_cents INTEGER NOT NULL DEFAULT 0,
    recurrence TEXT NOT NULL DEFAULT 'annual',
    lead_days INTEGER NOT NULL DEFAULT 30,
    evidence_required INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    due_date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO obligations
    (space_id, title, kind, owner, cost_cents, recurrence, lead_days, evidence_required, status, due_date)
VALUES
    (1, 'Car insurance renewal', 'insurance', 'Yasmine', 42000, 'annual', 30, 1, 'active', date('now', '+18 days')),
    (1, 'Home contents insurance', 'insurance', 'Anas', 31500, 'annual', 30, 0, 'active', date('now', '+75 days')),
    (1, 'Passport renewal', 'document', 'Anas', 0, 'quarterly', 60, 0, 'active', date('now', '+12 days')),
    (2, 'Domain SSL certificate', 'software', 'office@demo', 9900, 'annual', 14, 1, 'active', date('now', '+5 days')),
    (2, 'Company registration renewal', 'business', 'office@demo', 60000, 'annual', 30, 0, 'active', date('now', '+120 days'));
