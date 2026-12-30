-- The dock walk: somebody goes round the pontoons with a clipboard and finds a loose cleat, a fender
-- board worn through, a power pillar that trips. Written on a pad it is lost by Friday, and the cleat
-- is still loose in August when a boat pulls it out.
--
-- So a walk is recorded as a set of findings, one per berth, with what was seen and how bad it is. A
-- finding stands until somebody closes it, and closing it can point at the work order that fixed it,
-- because "we fixed it" without a job number is how the same cleat gets fixed twice.

CREATE TABLE IF NOT EXISTS inspections (
    id TEXT PRIMARY KEY,
    walked_on TEXT NOT NULL,
    walked_by TEXT NOT NULL CHECK (length(trim(walked_by)) >= 2),
    dock_id TEXT REFERENCES docks (id) ON DELETE SET NULL,
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS findings (
    id TEXT PRIMARY KEY,
    inspection_id TEXT NOT NULL REFERENCES inspections (id) ON DELETE CASCADE,
    berth_id TEXT NOT NULL REFERENCES berths (id) ON DELETE CASCADE,
    severity TEXT NOT NULL CHECK (severity IN ('note', 'watch', 'urgent')),
    summary TEXT NOT NULL CHECK (length(trim(summary)) >= 3),
    raised_on TEXT NOT NULL,
    closed_on TEXT,
    work_order_id TEXT REFERENCES work_orders (id) ON DELETE SET NULL,
    closed_note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS findings_by_berth ON findings (berth_id, raised_on);
CREATE INDEX IF NOT EXISTS findings_open ON findings (closed_on, severity);
