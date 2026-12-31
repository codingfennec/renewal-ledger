-- Reverse 002_domain: drop new tables and the columns added to obligations.
DROP TABLE IF EXISTS evidence;
DROP TABLE IF EXISTS obligation_events;
ALTER TABLE obligations DROP COLUMN contract_id;
ALTER TABLE obligations DROP COLUMN superseded_by_id;
ALTER TABLE obligations DROP COLUMN period_start;
ALTER TABLE obligations DROP COLUMN period_end;
DROP TABLE IF EXISTS contracts;
DROP TABLE IF EXISTS parties;
