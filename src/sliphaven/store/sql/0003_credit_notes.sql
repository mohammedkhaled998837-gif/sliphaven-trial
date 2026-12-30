-- A credit note corrects an invoice that has already taken money. Voiding is
-- only allowed before a payment lands; after that the correction is a credit,
-- which keeps the original document and its history intact.

ALTER TABLE invoices ADD COLUMN credited_cents INTEGER NOT NULL DEFAULT 0
    CHECK (credited_cents >= 0);

CREATE TABLE credit_notes (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    number TEXT NOT NULL UNIQUE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    issued_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX credit_notes_by_invoice ON credit_notes (invoice_id, issued_on);
