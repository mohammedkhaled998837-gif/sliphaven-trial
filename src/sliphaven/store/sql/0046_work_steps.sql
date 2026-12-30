-- A pontoon job is not one thing: lift the boat, weld the bracket, paint it, put the boat back. The
-- office writes the job down as a sentence and the contractor works through the steps in their head,
-- which is how a job is called finished with the painting not done.
--
-- So a job can carry its steps, each with the day it was done. The job is finished when the office
-- says so, not when the last step is ticked, because the steps are the contractor's list and the
-- closure is the yard's decision.

CREATE TABLE IF NOT EXISTS work_steps (
    id TEXT PRIMARY KEY,
    work_order_id TEXT NOT NULL REFERENCES work_orders (id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    body TEXT NOT NULL CHECK (length(trim(body)) >= 3),
    done_on TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS work_steps_by_order ON work_steps (work_order_id, ordinal);
