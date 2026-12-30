-- The yard keeps stock: fenders, dock lines, shackles, life rings, the paint the contractor asks for
-- every spring. It is bought in one lump and used a bit at a time on boats, and without a shelf count
-- nobody knows whether there is a life ring on the dock until somebody needs one.
--
-- An item carries what is on the shelf and the level it has to be reordered at, because the useful
-- question is not "how many fenders" but "which of these do I buy before the weekend". Every change to
-- the shelf is a movement with a reason on it, so a count that does not match is answered by the
-- movements rather than by an argument: received, issued to a boat, written off as damaged, or counted.

CREATE TABLE IF NOT EXISTS store_items (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE CHECK (length(trim(code)) >= 2),
    name TEXT NOT NULL CHECK (length(trim(name)) >= 2),
    unit TEXT NOT NULL,
    on_hand_milli INTEGER NOT NULL DEFAULT 0 CHECK (on_hand_milli >= 0),
    reorder_milli INTEGER NOT NULL DEFAULT 0 CHECK (reorder_milli >= 0),
    unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS store_movements (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES store_items (id) ON DELETE CASCADE,
    moved_on TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('received', 'issued', 'written_off', 'counted')),
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli > 0),
    contract_id TEXT REFERENCES contracts (id) ON DELETE SET NULL,
    berth_id TEXT REFERENCES berths (id) ON DELETE SET NULL,
    unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS store_movements_by_item ON store_movements (item_id, moved_on);
CREATE INDEX IF NOT EXISTS store_movements_by_day ON store_movements (moved_on);
