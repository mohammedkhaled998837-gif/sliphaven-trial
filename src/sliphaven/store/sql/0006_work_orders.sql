-- Dockside work is both money and downtime, and the marina tracked neither in
-- one place: a piling was replaced, the berth came out of service through a
-- closure, and the invoice from the contractor lived in a drawer. A work order
-- ties the two together, so a closure can say why the berth is shut and the
-- year's repair bill can be added up per berth.

CREATE TABLE work_orders (
    id TEXT PRIMARY KEY,
    berth_id TEXT REFERENCES berths(id),
    dock_id TEXT REFERENCES docks(id),
    summary TEXT NOT NULL CHECK (length(trim(summary)) > 0),
    contractor TEXT,
    status TEXT NOT NULL CHECK (status IN ('open', 'done', 'cancelled')),
    opened_on TEXT NOT NULL,
    due_on TEXT,
    completed_on TEXT,
    cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
    closure_id TEXT REFERENCES closures(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (berth_id IS NULL OR dock_id IS NULL),
    CHECK (status <> 'done' OR completed_on IS NOT NULL)
);

CREATE INDEX work_orders_open ON work_orders(status, opened_on);
CREATE INDEX work_orders_berth ON work_orders(berth_id);
CREATE INDEX work_orders_dock ON work_orders(dock_id);
