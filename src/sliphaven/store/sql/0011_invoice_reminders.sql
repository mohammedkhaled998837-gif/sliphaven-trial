-- Chasing an unpaid invoice is a conversation the office has to keep track of:
-- who was written to, on what day, and how. Without a record the marina either
-- writes twice in a week or forgets for a month, and neither is visible in the
-- ledger. A reminder names the invoice, the day it went out, the channel and an
-- optional note.
--
-- The row is a record of something that happened outside the tool, so it carries
-- no money of its own: the invoice's outstanding total is the only figure that
-- moves, and it moves when a payment or a credit lands, not here.

CREATE TABLE invoice_reminders (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    sent_on TEXT NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('email', 'post', 'phone', 'in_person')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX invoice_reminders_by_invoice ON invoice_reminders (invoice_id, sent_on);
