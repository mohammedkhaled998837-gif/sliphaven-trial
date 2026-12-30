-- Open work had no money against it: cost was only written when a job closed, so a backlog of
-- twenty jobs read as costing nothing. An estimate is what the marina expects the job to cost,
-- written down when it is opened, and it is what makes a backlog a number the office can act on.

ALTER TABLE work_orders ADD COLUMN estimate_cents INTEGER NOT NULL DEFAULT 0
    CHECK (estimate_cents >= 0);
