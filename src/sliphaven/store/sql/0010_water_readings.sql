-- Water was billed at a flat nightly rate whatever the boat used, because there
-- was nowhere to write a reading down. A marina that meters water bills it by
-- the cubic metre, and the plan needs a rate for it before a reading is worth
-- anything, so both arrive together.

ALTER TABLE rate_plans ADD COLUMN water_cents_per_m3 INTEGER NOT NULL DEFAULT 0
    CHECK (water_cents_per_m3 >= 0);

CREATE TABLE water_readings (
    id TEXT PRIMARY KEY,
    berth_id TEXT NOT NULL REFERENCES berths(id),
    contract_id TEXT REFERENCES contracts(id) ON DELETE CASCADE,
    stay_id TEXT REFERENCES stays(id) ON DELETE CASCADE,
    read_on TEXT NOT NULL,
    litres INTEGER NOT NULL CHECK (litres >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (berth_id, read_on, contract_id, stay_id)
);

CREATE INDEX water_readings_contract ON water_readings (contract_id, read_on);
