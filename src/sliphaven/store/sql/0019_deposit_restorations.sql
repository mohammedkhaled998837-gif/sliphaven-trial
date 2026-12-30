-- A forfeit is a judgement, and judgements get revisited: the cleat turned out to be
-- worn rather than broken, the bill was paid after all, the office was looking at the
-- wrong berth. Without a way back the only correction is a refund, which pays the owner
-- cash the marina never owed them and leaves the revenue overstated.
--
-- A restoration puts a kept deposit back on the liability with the reason on the record,
-- so the history reads forfeit then restored rather than a gap nobody can explain.
--
-- SQLite cannot widen a CHECK in place, so the table is rebuilt once more.

CREATE TABLE deposits_rebuilt (
    id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('received', 'refunded', 'forfeited', 'restored')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT,
    moved_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (
        kind IN ('received', 'refunded')
        OR (reason IS NOT NULL AND length(trim(reason)) >= 4)
    )
);

INSERT INTO deposits_rebuilt (id, contract_id, kind, amount_cents, reason, moved_on, created_at)
SELECT id, contract_id, kind, amount_cents, reason, moved_on, created_at FROM deposits;

DROP TABLE deposits;
ALTER TABLE deposits_rebuilt RENAME TO deposits;
CREATE INDEX deposits_by_contract ON deposits (contract_id, moved_on);
