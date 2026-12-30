-- An invoice that will never be collected is not a receivable: leaving it on
-- the books overstates what the marina is owed and keeps it in every aging
-- bucket for ever. A write-off records the decision, with the reason and the
-- day, and takes the amount out of receivables as a bad debt.
--
-- The ledger's account list is a CHECK that SQLite cannot widen in place, so the
-- table is rebuilt with the extra account and its entries copied across, the
-- same way the deposit account was added.

ALTER TABLE invoices ADD COLUMN written_off_cents INTEGER NOT NULL DEFAULT 0
    CHECK (written_off_cents >= 0);

CREATE TABLE ledger_entries_rebuilt (
    id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    account TEXT NOT NULL CHECK (account IN (
        'receivable', 'cash', 'berth_revenue', 'power_revenue', 'water_revenue',
        'other_revenue', 'customer_deposits', 'bad_debt'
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

CREATE TABLE write_offs (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    written_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX write_offs_by_invoice ON write_offs (invoice_id, written_on);
