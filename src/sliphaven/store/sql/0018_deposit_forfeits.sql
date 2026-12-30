-- Not every deposit goes back. A cleat is broken, a lock is lost, a bill is left
-- unpaid at the end of the season, and the office keeps part of the money instead
-- of refunding it. Until now the only movement the table could hold was money in
-- and money back out, so a kept deposit had to be faked as a refund plus a charge
-- on an invoice that had nothing to do with the damage.
--
-- A forfeit is a third kind of movement, and it needs a reason on the record: the
-- owner is entitled to know what the money was kept for, and the auditor will ask.
--
-- SQLite cannot widen a CHECK in place, so the table is rebuilt with the extra kind
-- and its rows copied across.

CREATE TABLE deposits_rebuilt (
    id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('received', 'refunded', 'forfeited')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT,
    moved_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (kind <> 'forfeited' OR (reason IS NOT NULL AND length(trim(reason)) >= 4))
);

INSERT INTO deposits_rebuilt (id, contract_id, kind, amount_cents, reason, moved_on, created_at)
SELECT id, contract_id, kind, amount_cents, NULL, moved_on, created_at FROM deposits;

DROP TABLE deposits;
ALTER TABLE deposits_rebuilt RENAME TO deposits;
CREATE INDEX deposits_by_contract ON deposits (contract_id, moved_on);
