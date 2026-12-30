-- A deposit held on a contract is money the marina already has. When the owner stops paying and the
-- berth still owes for the month, the honest move is to put that money against the invoice rather
-- than send a refund and chase the balance separately: the owner's account comes down by the same
-- amount either way, but only one of the two leaves the marina short of cash it already collected.
--
-- The movement needs its own kind, because a refund and an application both take money off the held
-- balance and only the refund puts it back in the owner's hand. SQLite cannot widen a CHECK in
-- place, so the table is rebuilt once more.

CREATE TABLE deposits_rebuilt (
    id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL
        CHECK (kind IN ('received', 'refunded', 'forfeited', 'restored', 'applied')),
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
