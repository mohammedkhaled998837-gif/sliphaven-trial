-- Money that arrives late costs the marina: the berth sat occupied by a boat whose
-- bill was not paid, and the office spent the morning chasing it. A late fee is
-- charged onto the invoice that is overdue, as its own line, and posts to its own
-- revenue account so a report can tell it apart from berthing income.
--
-- Both lists that SQLite holds as a CHECK are widened by rebuilding the table and
-- copying the rows across, the way the deposit and bad-debt accounts were added.

CREATE TABLE ledger_entries_rebuilt (
    id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    account TEXT NOT NULL CHECK (account IN (
        'receivable', 'cash', 'berth_revenue', 'power_revenue', 'water_revenue',
        'other_revenue', 'customer_deposits', 'bad_debt', 'late_fee_revenue'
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

CREATE TABLE invoice_lines_rebuilt (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 1),
    kind TEXT NOT NULL CHECK (kind IN (
        'berth', 'power', 'water', 'liveaboard', 'late_departure', 'discount',
        'adjustment', 'late_fee'
    )),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli >= 0),
    unit_amount_cents INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    UNIQUE (invoice_id, ordinal)
);

INSERT INTO invoice_lines_rebuilt
    (id, invoice_id, ordinal, kind, description, quantity_milli, unit_amount_cents, amount_cents)
SELECT id, invoice_id, ordinal, kind, description, quantity_milli, unit_amount_cents, amount_cents
  FROM invoice_lines;

DROP TABLE invoice_lines;
ALTER TABLE invoice_lines_rebuilt RENAME TO invoice_lines;
CREATE INDEX invoice_lines_by_invoice ON invoice_lines (invoice_id);

-- One fee per invoice per day: charging the same invoice twice on the same day is
-- a double entry, not a second fee.
CREATE TABLE invoice_late_fees (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    charged_on TEXT NOT NULL,
    days_late INTEGER NOT NULL CHECK (days_late > 0),
    rate_bps INTEGER NOT NULL CHECK (rate_bps > 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at TEXT NOT NULL,
    UNIQUE (invoice_id, charged_on)
);
