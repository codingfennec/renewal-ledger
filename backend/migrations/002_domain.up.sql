-- Domain schema: parties, contracts, events (append-only), evidence.
-- Extends obligations with contract linkage + supersession pointer.

CREATE TABLE parties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    space_id INTEGER NOT NULL REFERENCES spaces(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'person' CHECK (kind IN ('person', 'company', 'institution')),
    contact_email TEXT NOT NULL DEFAULT '',
    contact_phone TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE contracts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    space_id INTEGER NOT NULL REFERENCES spaces(id),
    title TEXT NOT NULL,
    counterparty_id INTEGER REFERENCES parties(id),
    cost_cents INTEGER NOT NULL DEFAULT 0,
    renewal_anchor_date TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended', 'pending')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

ALTER TABLE obligations ADD COLUMN contract_id INTEGER REFERENCES contracts(id);
ALTER TABLE obligations ADD COLUMN superseded_by_id INTEGER REFERENCES obligations(id);
ALTER TABLE obligations ADD COLUMN period_start TEXT;
ALTER TABLE obligations ADD COLUMN period_end TEXT;

CREATE TABLE obligation_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    obligation_id INTEGER NOT NULL REFERENCES obligations(id),
    action TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'system',
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    obligation_id INTEGER NOT NULL REFERENCES obligations(id),
    kind TEXT NOT NULL CHECK (kind IN ('receipt', 'document', 'confirmation', 'photo')),
    label TEXT NOT NULL,
    stored_path TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Seed fixtures (skip if rows already exist, so re-migrating preserves data).
INSERT INTO parties (space_id, name, kind, contact_email, contact_phone, notes)
SELECT 1, 'Yasmine Bouchareb', 'person', 'yasmine@family.example', '+216 55 214 809', 'Primary household contact'
WHERE NOT EXISTS (SELECT 1 FROM parties);

INSERT INTO parties (space_id, name, kind, contact_email, notes)
SELECT 1, 'Mutuel Assurance Maghreb', 'institution', 'renewals@mam.example', 'Insurer for car + home policies'
WHERE NOT EXISTS (SELECT 1 FROM parties WHERE name = 'Mutuel Assurance Maghreb');

INSERT INTO parties (space_id, name, kind, contact_email, notes)
SELECT 2, 'Tunisian Domain Registrar (TunNIC)', 'institution', 'ops@tunnic.example', 'Registry for .tn domains and SSL'
WHERE NOT EXISTS (SELECT 1 FROM parties WHERE name = 'Tunisian Domain Registrar (TunNIC)');

INSERT INTO parties (space_id, name, kind, contact_email, notes)
SELECT 2, 'Demo Business Accounting', 'company', 'accounting@demo.example', 'Handles renewals and invoices'
WHERE NOT EXISTS (SELECT 1 FROM parties WHERE name = 'Demo Business Accounting');

INSERT INTO contracts (space_id, title, counterparty_id, cost_cents, renewal_anchor_date, status, notes)
SELECT 1, 'Car insurance policy — Mutuel Maghreb', p.id, 42000, date('now', '+18 days'), 'active', 'Third-party liability + theft'
FROM parties p WHERE p.name = 'Mutuel Assurance Maghreb'
AND NOT EXISTS (SELECT 1 FROM contracts WHERE title = 'Car insurance policy — Mutuel Maghreb');

INSERT INTO contracts (space_id, title, counterparty_id, cost_cents, renewal_anchor_date, status, notes)
SELECT 1, 'Home contents insurance — Mutuel Maghreb', p.id, 31500, date('now', '+75 days'), 'active', 'Covers furniture and electronics'
FROM parties p WHERE p.name = 'Mutuel Assurance Maghreb'
AND NOT EXISTS (SELECT 1 FROM contracts WHERE title = 'Home contents insurance — Mutuel Maghreb');

INSERT INTO contracts (space_id, title, counterparty_id, cost_cents, renewal_anchor_date, status, notes)
SELECT 2, 'SSL certificate bundle — TunNIC', p.id, 9900, date('now', '+5 days'), 'active', 'Wildcard cert for *.demo.example'
FROM parties p WHERE p.name = 'Tunisian Domain Registrar (TunNIC)'
AND NOT EXISTS (SELECT 1 FROM contracts WHERE title = 'SSL certificate bundle — TunNIC');

INSERT INTO contracts (space_id, title, counterparty_id, cost_cents, renewal_anchor_date, status, notes)
SELECT 2, 'Company registration — Demo Business', p.id, 60000, date('now', '+120 days'), 'active', 'Annual trade-register renewal'
FROM parties p WHERE p.name = 'Demo Business Accounting'
AND NOT EXISTS (SELECT 1 FROM contracts WHERE title = 'Company registration — Demo Business');

-- Link seeded obligations to their contracts (only where not yet linked).
UPDATE obligations SET contract_id = (
    SELECT c.id FROM contracts c WHERE c.title = 'Car insurance policy — Mutuel Maghreb'
) WHERE title = 'Car insurance renewal' AND contract_id IS NULL;

UPDATE obligations SET contract_id = (
    SELECT c.id FROM contracts c WHERE c.title = 'Home contents insurance — Mutuel Maghreb'
) WHERE title = 'Home contents insurance' AND contract_id IS NULL;

UPDATE obligations SET contract_id = (
    SELECT c.id FROM contracts c WHERE c.title = 'SSL certificate bundle — TunNIC'
) WHERE title = 'Domain SSL certificate' AND contract_id IS NULL;

UPDATE obligations SET contract_id = (
    SELECT c.id FROM contracts c WHERE c.title = 'Company registration — Demo Business'
) WHERE title = 'Company registration renewal' AND contract_id IS NULL;

-- Seed events + evidence for demo obligations (idempotent).
INSERT INTO obligation_events (obligation_id, action, from_status, to_status, actor, reason)
SELECT o.id, 'created', NULL, 'active', 'seed', 'Demo fixture'
FROM obligations o WHERE o.title = 'Car insurance renewal'
AND NOT EXISTS (SELECT 1 FROM obligation_events WHERE obligation_id = o.id);

INSERT INTO obligation_events (obligation_id, action, from_status, to_status, actor, reason)
SELECT o.id, 'created', NULL, 'active', 'seed', 'Demo fixture'
FROM obligations o WHERE o.title = 'Domain SSL certificate'
AND NOT EXISTS (SELECT 1 FROM obligation_events WHERE obligation_id = o.id);

INSERT INTO evidence (obligation_id, kind, label, stored_path, notes, added_by)
SELECT o.id, 'confirmation', 'Insurer renewal confirmation email', 'fixtures/car-insurance-confirmation.txt',
       'Email from renewals@mam.example confirming premium quote', 'Yasmine'
FROM obligations o WHERE o.title = 'Car insurance renewal'
AND NOT EXISTS (SELECT 1 FROM evidence WHERE obligation_id = o.id);

INSERT INTO evidence (obligation_id, kind, label, stored_path, notes, added_by)
SELECT o.id, 'receipt', 'SSL certificate invoice', 'fixtures/ssl-invoice.pdf',
       'TunNIC invoice #TN-2211 for wildcard cert', 'office@demo'
FROM obligations o WHERE o.title = 'Domain SSL certificate'
AND NOT EXISTS (SELECT 1 FROM evidence WHERE obligation_id = o.id);
