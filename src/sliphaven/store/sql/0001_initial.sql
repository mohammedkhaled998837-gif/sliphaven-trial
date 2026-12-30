-- The berth inventory, the people and boats that use it, the occupancy records
-- that reserve it, and the money that settles the season.
--
-- Conventions: money is INTEGER cents, dimensions are INTEGER millimetres,
-- dates are TEXT 'YYYY-MM-DD', instants are TEXT ISO-8601 in UTC. Enum columns
-- carry a CHECK list that mirrors sliphaven.spec.enums.

CREATE TABLE marinas (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    currency TEXT NOT NULL DEFAULT 'USD' CHECK (length(currency) = 3),
    created_at TEXT NOT NULL
);

CREATE TABLE marina_settings (
    marina_id TEXT NOT NULL REFERENCES marinas(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (marina_id, key)
);

CREATE TABLE docks (
    id TEXT PRIMARY KEY,
    marina_id TEXT NOT NULL REFERENCES marinas(id) ON DELETE RESTRICT,
    code TEXT NOT NULL CHECK (length(trim(code)) > 0),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    UNIQUE (marina_id, code)
);

CREATE TABLE berths (
    id TEXT PRIMARY KEY,
    dock_id TEXT NOT NULL REFERENCES docks(id) ON DELETE RESTRICT,
    code TEXT NOT NULL CHECK (length(trim(code)) > 0),
    berth_class TEXT NOT NULL
        CHECK (berth_class IN ('small', 'medium', 'large', 'superyacht')),
    length_mm INTEGER NOT NULL CHECK (length_mm > 0),
    beam_mm INTEGER NOT NULL CHECK (beam_mm > 0),
    depth_mm INTEGER NOT NULL CHECK (depth_mm >= 0),
    power_amps INTEGER NOT NULL DEFAULT 0 CHECK (power_amps >= 0),
    has_water INTEGER NOT NULL DEFAULT 1 CHECK (has_water IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'in_service'
        CHECK (status IN ('in_service', 'out_of_service')),
    UNIQUE (dock_id, code)
);

CREATE INDEX berths_by_class ON berths (berth_class, status);

CREATE TABLE owners (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    email TEXT,
    phone TEXT,
    tax_id TEXT,
    billing_address TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE vessels (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE RESTRICT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    registration TEXT NOT NULL CHECK (length(trim(registration)) > 0),
    loa_mm INTEGER NOT NULL CHECK (loa_mm > 0),
    beam_mm INTEGER NOT NULL CHECK (beam_mm > 0),
    draft_mm INTEGER NOT NULL CHECK (draft_mm >= 0),
    vessel_type TEXT NOT NULL
        CHECK (vessel_type IN ('sail', 'motor', 'catamaran', 'workboat')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (registration)
);

CREATE INDEX vessels_by_owner ON vessels (owner_id);

CREATE TABLE rate_plans (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE CHECK (length(trim(code)) > 0),
    berth_class TEXT NOT NULL
        CHECK (berth_class IN ('small', 'medium', 'large', 'superyacht')),
    season TEXT NOT NULL CHECK (season IN ('summer', 'winter')),
    unit TEXT NOT NULL CHECK (unit IN ('night', 'month')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    min_nights INTEGER NOT NULL DEFAULT 1 CHECK (min_nights >= 1),
    liveaboard_cents_per_night INTEGER NOT NULL DEFAULT 0
        CHECK (liveaboard_cents_per_night >= 0),
    water_cents_per_night INTEGER NOT NULL DEFAULT 0
        CHECK (water_cents_per_night >= 0),
    power_included_kwh_milli INTEGER NOT NULL DEFAULT 0
        CHECK (power_included_kwh_milli >= 0),
    effective_from TEXT NOT NULL
);

CREATE INDEX rate_plans_by_key
    ON rate_plans (berth_class, season, unit, effective_from);

CREATE TABLE power_tiers (
    plan_id TEXT NOT NULL REFERENCES rate_plans(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 1),
    up_to_kwh_milli INTEGER CHECK (up_to_kwh_milli IS NULL OR up_to_kwh_milli > 0),
    cents_per_kwh INTEGER NOT NULL CHECK (cents_per_kwh >= 0),
    PRIMARY KEY (plan_id, ordinal)
);

CREATE TABLE contracts (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE RESTRICT,
    vessel_id TEXT NOT NULL REFERENCES vessels(id) ON DELETE RESTRICT,
    berth_id TEXT NOT NULL REFERENCES berths(id) ON DELETE RESTRICT,
    season TEXT NOT NULL CHECK (season IN ('summer', 'winter')),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    rate_plan_id TEXT NOT NULL REFERENCES rate_plans(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'active', 'suspended', 'terminated')),
    deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (end_date > start_date)
);

CREATE INDEX contracts_by_berth_window ON contracts (berth_id, start_date, end_date);
CREATE INDEX contracts_by_vessel ON contracts (vessel_id, status);
CREATE INDEX contracts_by_owner ON contracts (owner_id, status);

CREATE TABLE stays (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE RESTRICT,
    vessel_id TEXT NOT NULL REFERENCES vessels(id) ON DELETE RESTRICT,
    berth_id TEXT NOT NULL REFERENCES berths(id) ON DELETE RESTRICT,
    arrival_date TEXT NOT NULL,
    departure_date TEXT NOT NULL,
    rate_plan_id TEXT NOT NULL REFERENCES rate_plans(id) ON DELETE RESTRICT,
    liveaboard INTEGER NOT NULL DEFAULT 0 CHECK (liveaboard IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'checked_in', 'checked_out', 'cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (departure_date > arrival_date)
);

CREATE INDEX stays_by_berth_window ON stays (berth_id, arrival_date, departure_date);
CREATE INDEX stays_by_vessel ON stays (vessel_id, status);

CREATE TABLE closures (
    id TEXT PRIMARY KEY,
    berth_id TEXT REFERENCES berths(id) ON DELETE CASCADE,
    dock_id TEXT REFERENCES docks(id) ON DELETE CASCADE,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    created_at TEXT NOT NULL,
    CHECK (end_date > start_date),
    CHECK ((berth_id IS NULL) <> (dock_id IS NULL))
);

CREATE INDEX closures_by_berth ON closures (berth_id, start_date, end_date);
CREATE INDEX closures_by_dock ON closures (dock_id, start_date, end_date);

CREATE TABLE waitlist_entries (
    id TEXT PRIMARY KEY,
    vessel_id TEXT NOT NULL REFERENCES vessels(id) ON DELETE RESTRICT,
    owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE RESTRICT,
    berth_class TEXT NOT NULL
        CHECK (berth_class IN ('small', 'medium', 'large', 'superyacht')),
    min_length_mm INTEGER NOT NULL DEFAULT 0 CHECK (min_length_mm >= 0),
    requested_from TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0 CHECK (priority >= 0),
    status TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'offered', 'placed', 'withdrawn')),
    created_at TEXT NOT NULL
);

CREATE INDEX waitlist_by_class ON waitlist_entries (berth_class, status, priority, requested_from);

CREATE TABLE meter_readings (
    id TEXT PRIMARY KEY,
    berth_id TEXT NOT NULL REFERENCES berths(id) ON DELETE RESTRICT,
    contract_id TEXT REFERENCES contracts(id) ON DELETE CASCADE,
    stay_id TEXT REFERENCES stays(id) ON DELETE CASCADE,
    read_on TEXT NOT NULL,
    kwh_milli INTEGER NOT NULL CHECK (kwh_milli >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (berth_id, read_on, contract_id, stay_id)
);

CREATE TABLE invoices (
    id TEXT PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    subject_kind TEXT NOT NULL CHECK (subject_kind IN ('contract', 'stay')),
    subject_id TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'issued', 'void')),
    issued_on TEXT,
    total_cents INTEGER NOT NULL DEFAULT 0,
    paid_cents INTEGER NOT NULL DEFAULT 0 CHECK (paid_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (period_end > period_start),
    CHECK (issued_on IS NOT NULL OR status = 'draft'),
    UNIQUE (subject_kind, subject_id, period_start)
);

CREATE INDEX invoices_by_status ON invoices (status, period_start);

CREATE TABLE invoice_lines (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 1),
    kind TEXT NOT NULL CHECK (kind IN (
        'berth', 'power', 'water', 'liveaboard', 'late_departure', 'discount', 'adjustment'
    )),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli >= 0),
    unit_amount_cents INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    UNIQUE (invoice_id, ordinal)
);

CREATE TABLE payments (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE RESTRICT,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    method TEXT NOT NULL CHECK (length(trim(method)) > 0),
    received_on TEXT NOT NULL,
    reference TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX payments_by_invoice ON payments (invoice_id, received_on);

CREATE TABLE ledger_entries (
    id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    account TEXT NOT NULL CHECK (account IN (
        'receivable', 'cash', 'berth_revenue', 'power_revenue', 'water_revenue', 'other_revenue'
    )),
    debit_cents INTEGER NOT NULL DEFAULT 0 CHECK (debit_cents >= 0),
    credit_cents INTEGER NOT NULL DEFAULT 0 CHECK (credit_cents >= 0),
    memo TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK ((debit_cents = 0) <> (credit_cents = 0))
);

CREATE INDEX ledger_by_group ON ledger_entries (group_id);
CREATE INDEX ledger_by_account ON ledger_entries (account);

CREATE TABLE audit_events (
    id TEXT PRIMARY KEY,
    at TEXT NOT NULL,
    actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
    action TEXT NOT NULL CHECK (length(trim(action)) > 0),
    entity TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX audit_by_entity ON audit_events (entity, entity_id, at);
