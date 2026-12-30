-- Money the marina gave back. A payment is recorded as money in, and until now
-- there was no way to record money out against an invoice: an owner who paid for a
-- month the boat never used could only be written off, which says the marina gave up
-- on the debt rather than that it handed the money back.
--
-- A refund is its own document with its own reason and day, and it reduces what the
-- invoice has taken rather than its total, because the bill was for the same work.

CREATE TABLE refunds (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    method TEXT NOT NULL CHECK (length(trim(method)) > 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    refunded_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX refunds_by_invoice ON refunds (invoice_id, refunded_on);
