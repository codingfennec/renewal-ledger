-- Reverse 003: drop the notice-window additions, keeping all other rows.
DROP TABLE IF EXISTS holidays;

ALTER TABLE obligations DROP COLUMN notice_basis;
