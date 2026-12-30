-- The shelf is bought from somebody, and the order is the only record of what is on its way. Without
-- it the yard orders the same fenders twice, or waits a fortnight for a shackle nobody wrote down.
--
-- A supplier is a name and how to reach them. An order is a supplier, a day it was placed and a state
-- that only moves one way: ordered, received, cancelled. Its lines are the items, how many and what
-- they cost, and they are copied into the order rather than read off the shelf, because the price in
-- the catalogue changes and the order has to say what was agreed.

CREATE TABLE IF NOT EXISTS suppliers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) >= 2),
    contact TEXT,
    account_ref TEXT,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS suppliers_by_name ON suppliers (name);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers (id) ON DELETE RESTRICT,
    ordered_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ordered' CHECK (status IN ('ordered', 'received', 'cancelled')),
    received_on TEXT,
    cancelled_on TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchase_order_lines (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES purchase_orders (id) ON DELETE CASCADE,
    item_id TEXT NOT NULL REFERENCES store_items (id) ON DELETE RESTRICT,
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli > 0),
    unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
    ordinal INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS purchase_orders_by_supplier ON purchase_orders (supplier_id, ordered_on);
CREATE INDEX IF NOT EXISTS purchase_order_lines_by_order ON purchase_order_lines (order_id, ordinal);
