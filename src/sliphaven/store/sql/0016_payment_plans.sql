-- An owner who cannot pay a season's bill in one go agrees a schedule instead of
-- drifting into arrears. The plan belongs to one invoice, names the days the money
-- is due, and holds each instalment as its own row so a payment can be matched
-- against a day rather than against a hope.
--
-- The plan is written down as dates and amounts the office can read out to the
-- owner, not as a rule the tool re-derives later: what was agreed is what was
-- agreed, even if the invoice total moves afterwards.

CREATE TABLE payment_plans (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    instalments INTEGER NOT NULL CHECK (instalments >= 2 AND instalments <= 12),
    every_days INTEGER NOT NULL CHECK (every_days >= 1 AND every_days <= 90),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    agreed_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX payment_plans_by_invoice ON payment_plans (invoice_id);

CREATE TABLE plan_instalments (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES payment_plans(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 1),
    due_on TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    UNIQUE (plan_id, ordinal)
);

CREATE INDEX plan_instalments_by_due ON plan_instalments (plan_id, due_on);
