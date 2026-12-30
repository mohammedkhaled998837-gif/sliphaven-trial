-- The fuel dock: a tank the yard fills from a road tanker and sells by the litre to boats that come
-- in for it. Two figures decide whether it makes money, and both change without anybody writing them
-- down: what the litre cost when the tank was filled, and what the yard sells it for.
--
-- So the tank carries the cost and the price it is selling at, and every change to what is in it is a
-- movement with a reason: a delivery, a sale to a boat, a dip that found the gauge was wrong, or a
-- loss that went on the ground. The sale is where the money is, so a sale can name the contract or the
-- berth it went to, and the price it was actually sold at, because a berth holder on a season rate
-- does not pay the pump price.

CREATE TABLE IF NOT EXISTS fuel_tanks (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE CHECK (length(trim(code)) >= 1),
    grade TEXT NOT NULL CHECK (grade IN ('diesel', 'petrol', 'two_stroke')),
    capacity_milli INTEGER NOT NULL CHECK (capacity_milli > 0),
    on_hand_milli INTEGER NOT NULL DEFAULT 0 CHECK (on_hand_milli >= 0),
    cost_cents_per_litre INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents_per_litre >= 0),
    price_cents_per_litre INTEGER NOT NULL DEFAULT 0 CHECK (price_cents_per_litre >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fuel_movements (
    id TEXT PRIMARY KEY,
    tank_id TEXT NOT NULL REFERENCES fuel_tanks (id) ON DELETE CASCADE,
    moved_on TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('delivery', 'sale', 'dip', 'loss')),
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli > 0),
    price_cents_per_litre INTEGER NOT NULL DEFAULT 0 CHECK (price_cents_per_litre >= 0),
    cost_cents_per_litre INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents_per_litre >= 0),
    contract_id TEXT REFERENCES contracts (id) ON DELETE SET NULL,
    berth_id TEXT REFERENCES berths (id) ON DELETE SET NULL,
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS fuel_movements_by_tank ON fuel_movements (tank_id, moved_on);
CREATE INDEX IF NOT EXISTS fuel_movements_by_day ON fuel_movements (moved_on);
