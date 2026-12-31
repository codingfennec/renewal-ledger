-- Notice windows + escalation ladder.
-- obligations.notice_basis selects calendar vs business-day lead-time subtraction;
-- holidays feeds the business-day math.

ALTER TABLE obligations ADD COLUMN notice_basis TEXT NOT NULL DEFAULT 'calendar'
    CHECK (notice_basis IN ('calendar', 'business'));

CREATE TABLE holidays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    recurring INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Fixed-date public holidays (Tunisia). Religious/movable dates are managed at
-- runtime through /api/holidays so the seed stays deterministic.
INSERT INTO holidays (day, name, recurring) VALUES
    ('2026-01-01', 'New Year', 1),
    ('2026-03-09', 'Martyrs’ Day', 1),
    ('2026-03-20', 'Independence Day', 1),
    ('2026-04-09', 'Heroes’ Day', 1),
    ('2026-07-25', 'Revolution Day', 1),
    ('2026-08-13', 'Women’s Day', 1),
    ('2026-10-15', 'Evacuation Day', 1),
    ('2026-12-17', 'Revolution and Youth Day', 1),
    ('2027-01-01', 'New Year', 1),
    ('2027-03-09', 'Martyrs’ Day', 1),
    ('2027-03-20', 'Independence Day', 1),
    ('2027-04-09', 'Heroes’ Day', 1),
    ('2027-07-25', 'Revolution Day', 1),
    ('2027-08-13', 'Women’s Day', 1),
    ('2027-10-15', 'Evacuation Day', 1),
    ('2027-12-17', 'Revolution and Youth Day', 1);

-- Demo obligations get meaningful notice policies.
UPDATE obligations SET notice_basis = 'business' WHERE kind IN ('business', 'software');
