-- Suspensions stop billing for a contract over a window without ending it, and
-- a stay records when the boat actually left so a late departure can be priced.

CREATE TABLE contract_suspensions (
    id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    created_at TEXT NOT NULL,
    CHECK (end_date > start_date)
);

CREATE INDEX suspensions_by_contract
    ON contract_suspensions (contract_id, start_date, end_date);

ALTER TABLE stays ADD COLUMN checked_out_on TEXT;
