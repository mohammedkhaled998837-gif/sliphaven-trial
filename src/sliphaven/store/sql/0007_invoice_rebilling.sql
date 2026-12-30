-- A month that was invoiced in error and then voided has to be billable again,
-- and the constraint that allowed one invoice per subject and period stopped
-- that: the office could cancel a wrong invoice and then could not raise the
-- right one.
--
-- SQLite cannot drop a table constraint, so the tables that carry an invoice are
-- rebuilt with the same columns and rows, and the constraint comes back as a
-- partial unique index that ignores the void ones.
--
-- The order matters. Dropping the parent while the children still point at it
-- would fire their CASCADE and RESTRICT actions, and deferring the foreign keys
-- does not help: SQLite counts a violation when the parent goes away and only
-- clears the count on an insert, not on a rename. So the rows are parked in
-- temporary tables, every child is dropped before its parent, and the children
-- are filled again once the new parent holds the rows they point at.
--
-- The migration registry applies each file once. Applied twice, the first
-- CREATE fails on the leftover temporary table and the transaction rolls back,
-- so a second run leaves the schema as it found it rather than half rebuilt.

CREATE TEMP TABLE invoices_keep AS SELECT * FROM invoices;
CREATE TEMP TABLE invoice_lines_keep AS SELECT * FROM invoice_lines;
CREATE TEMP TABLE payments_keep AS SELECT * FROM payments;
CREATE TEMP TABLE credit_notes_keep AS SELECT * FROM credit_notes;

DROP TABLE payments;
DROP TABLE credit_notes;
DROP TABLE invoice_lines;
DROP TABLE invoices;

CREATE TABLE invoices (
    id TEXT PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    subject_kind TEXT NOT NULL CHECK (subject_kind IN ('contract', 'stay')),
    subject_id TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'issued', 'void')),
    issued_on TEXT,
    total_cents INTEGER NOT NULL DEFAULT 0,
    paid_cents INTEGER NOT NULL DEFAULT 0 CHECK (paid_cents >= 0),
    created_at TEXT NOT NULL,
    credited_cents INTEGER NOT NULL DEFAULT 0 CHECK (credited_cents >= 0),
    CHECK (period_end > period_start),
    CHECK (issued_on IS NOT NULL OR status = 'draft')
);

INSERT INTO invoices (
    id, number, subject_kind, subject_id, period_start, period_end, status, issued_on,
    total_cents, paid_cents, created_at, credited_cents
)
SELECT
    id, number, subject_kind, subject_id, period_start, period_end, status, issued_on,
    total_cents, paid_cents, created_at, credited_cents
FROM invoices_keep;

CREATE TABLE invoice_lines (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 1),
    kind TEXT NOT NULL CHECK (kind IN (
        'berth', 'power', 'water', 'liveaboard', 'late_departure', 'discount', 'adjustment'
    )),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli >= 0),
    unit_amount_cents INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    UNIQUE (invoice_id, ordinal)
);

INSERT INTO invoice_lines
SELECT id, invoice_id, ordinal, kind, description, quantity_milli, unit_amount_cents, amount_cents
FROM invoice_lines_keep;

CREATE TABLE payments (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    method TEXT NOT NULL CHECK (length(trim(method)) > 0),
    received_on TEXT NOT NULL,
    reference TEXT,
    created_at TEXT NOT NULL
);

INSERT INTO payments
SELECT id, invoice_id, amount_cents, method, received_on, reference, created_at FROM payments_keep;

CREATE TABLE credit_notes (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    number TEXT NOT NULL UNIQUE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    issued_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);

INSERT INTO credit_notes
SELECT id, invoice_id, number, amount_cents, reason, issued_on, created_at FROM credit_notes_keep;

DROP TABLE invoices_keep;
DROP TABLE invoice_lines_keep;
DROP TABLE payments_keep;
DROP TABLE credit_notes_keep;

CREATE INDEX invoices_by_status ON invoices (status, period_start);
CREATE UNIQUE INDEX invoices_one_per_period
    ON invoices (subject_kind, subject_id, period_start)
    WHERE status <> 'void';
CREATE INDEX payments_by_invoice ON payments (invoice_id, received_on);
CREATE INDEX credit_notes_by_invoice ON credit_notes (invoice_id, issued_on);
