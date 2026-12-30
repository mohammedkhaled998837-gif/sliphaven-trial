-- A deposit is money the marina holds and must give back, so it is a liability,
-- not revenue. Until now the amount was recorded on the contract and nowhere
-- else: the cash arrived and the ledger never saw it, which left the trial
-- balance short of what the bank showed.
--
-- SQLite cannot widen a CHECK in place, so the ledger table is rebuilt with the
-- extra account and its entries copied across.

CREATE TABLE ledger_entries_rebuilt (
    id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    account TEXT NOT NULL CHECK (account IN (
        'receivable', 'cash', 'berth_revenue', 'power_revenue', 'water_revenue',
        'other_revenue', 'customer_deposits'
    )),
    debit_cents INTEGER NOT NULL DEFAULT 0 CHECK (debit_cents >= 0),
    credit_cents INTEGER NOT NULL DEFAULT 0 CHECK (credit_cents >= 0),
    memo TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((debit_cents = 0) <> (credit_cents = 0))
);

INSERT INTO ledger_entries_rebuilt (id, group_id, account, debit_cents, credit_cents, memo, created_at)
SELECT id, group_id, account, debit_cents, credit_cents, memo, created_at FROM ledger_entries;

DROP TABLE ledger_entries;
ALTER TABLE ledger_entries_rebuilt RENAME TO ledger_entries;
CREATE INDEX ledger_by_group ON ledger_entries (group_id);
CREATE INDEX ledger_by_account ON ledger_entries (account);

-- Every movement of a deposit, so the position is the sum of the rows rather
-- than something reconstructed from ledger memos.
CREATE TABLE deposits (
    id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('received', 'refunded')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    moved_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX deposits_by_contract ON deposits (contract_id, moved_on);
