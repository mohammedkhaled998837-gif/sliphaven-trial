-- A closed job recorded what the contractor charged and nothing else: the marina carried the cost
-- and the owner whose berth was repaired was never billed for it. Billing a job writes the invoice
-- and the figure on the work order, so the same repair cannot reach an owner twice.

ALTER TABLE work_orders ADD COLUMN billed_cents INTEGER NOT NULL DEFAULT 0;

ALTER TABLE work_orders ADD COLUMN billed_on TEXT;

ALTER TABLE work_orders ADD COLUMN invoice_id TEXT;

ALTER TABLE work_orders ADD COLUMN bill_reason TEXT;
