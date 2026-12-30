"""Migrations apply once, in order, atomically, and refuse an inconsistent set."""

from __future__ import annotations

import sqlite3

import pytest

from sliphaven.clock import FixedClock
from sliphaven.errors import StorageError
from sliphaven.store.migrations import (
    Migration,
    applied_versions,
    apply_migrations,
    load_migrations,
    split_statements,
)

CLOCK = FixedClock()


def test_shipped_migrations_are_contiguous() -> None:
    migrations = load_migrations()
    assert [migration.version for migration in migrations] == list(range(1, len(migrations) + 1))
    assert all(migration.sql.strip() for migration in migrations)


def test_initial_schema_creates_every_table(raw_connection: sqlite3.Connection) -> None:
    applied = apply_migrations(raw_connection, clock=CLOCK)
    assert applied == [migration.version for migration in load_migrations()]
    tables = {
        row["name"]
        for row in raw_connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    expected = {
        "marinas",
        "marina_settings",
        "docks",
        "berths",
        "owners",
        "vessels",
        "rate_plans",
        "power_tiers",
        "contracts",
        "stays",
        "closures",
        "waitlist_entries",
        "meter_readings",
        "invoices",
        "invoice_lines",
        "payments",
        "ledger_entries",
        "audit_events",
        "schema_migrations",
        "contract_suspensions",
        "credit_notes",
    }
    assert expected <= tables


def test_second_run_applies_nothing(raw_connection: sqlite3.Connection) -> None:
    apply_migrations(raw_connection, clock=CLOCK)
    assert apply_migrations(raw_connection, clock=CLOCK) == []
    assert applied_versions(raw_connection) == list(range(1, len(load_migrations()) + 1))


def test_gap_in_the_registry_is_refused(raw_connection: sqlite3.Connection) -> None:
    with pytest.raises(StorageError):
        apply_migrations(
            raw_connection,
            clock=CLOCK,
            migrations=[
                Migration(1, "one", "CREATE TABLE a (x INTEGER);"),
                Migration(3, "three", "CREATE TABLE c (x INTEGER);"),
            ],
        )


def test_database_newer_than_the_build_is_refused(raw_connection: sqlite3.Connection) -> None:
    newer = [
        Migration(1, "one", "CREATE TABLE a (x INTEGER);"),
        Migration(2, "two", "CREATE TABLE b (x INTEGER);"),
    ]
    apply_migrations(raw_connection, clock=CLOCK, migrations=newer)
    with pytest.raises(StorageError):
        apply_migrations(raw_connection, clock=CLOCK, migrations=[Migration(1, "one", "SELECT 1;")])


def test_a_failing_migration_leaves_nothing_behind(raw_connection: sqlite3.Connection) -> None:
    bad = [Migration(1, "bad", "CREATE TABLE once (x INTEGER);\nCREATE TABLE once (x INTEGER);\n")]
    with pytest.raises(sqlite3.Error):
        apply_migrations(raw_connection, clock=CLOCK, migrations=bad)
    tables = {
        row["name"]
        for row in raw_connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert "once" not in tables
    assert applied_versions(raw_connection) == []


def test_scripts_split_on_statement_boundaries() -> None:
    script = "CREATE TABLE a (x INTEGER);\n-- a comment\nINSERT INTO a VALUES (1);\n"
    assert len(split_statements(script)) == 2


def test_trigger_bodies_stay_in_one_statement() -> None:
    script = (
        "CREATE TABLE a (x INTEGER);\n"
        "CREATE TRIGGER t AFTER INSERT ON a BEGIN\n"
        "  UPDATE a SET x = 1;\n"
        "  UPDATE a SET x = 2;\n"
        "END;\n"
    )
    statements = split_statements(script)
    assert len(statements) == 2
    assert statements[1].startswith("CREATE TRIGGER")


def test_unterminated_script_is_refused() -> None:
    with pytest.raises(StorageError):
        split_statements("CREATE TABLE a (x INTEGER)")


def test_the_rebilling_migration_keeps_every_row_and_orphans_nothing(
    raw_connection: sqlite3.Connection,
) -> None:
    plan = load_migrations()
    apply_migrations(raw_connection, clock=CLOCK, migrations=plan[:6])
    raw_connection.execute(
        "INSERT INTO invoices (id, number, subject_kind, subject_id, period_start, period_end, "
        "status, issued_on, total_cents, paid_cents, created_at, credited_cents) VALUES "
        "('inv-1', 'INV-1', 'contract', 'ctr-1', '2026-05-01', '2026-06-01', 'issued', "
        "'2026-05-01', 124000, 1000, '2026-05-01T08:00:00+00:00', 500)"
    )
    raw_connection.execute(
        "INSERT INTO invoice_lines (id, invoice_id, ordinal, kind, description, quantity_milli, "
        "unit_amount_cents, amount_cents) VALUES "
        "('lin-1', 'inv-1', 1, 'berth', 'Berth A1 for May', 1000, 124000, 124000)"
    )
    raw_connection.execute(
        "INSERT INTO payments (id, invoice_id, amount_cents, method, received_on, reference, "
        "created_at) VALUES ('pay-1', 'inv-1', 1000, 'card', '2026-05-04', NULL, "
        "'2026-05-04T08:00:00+00:00')"
    )
    raw_connection.execute(
        "INSERT INTO credit_notes (id, invoice_id, number, amount_cents, reason, issued_on, "
        "created_at) VALUES ('crn-1', 'inv-1', 'CRN-1', 500, 'Goodwill', '2026-05-05', "
        "'2026-05-05T08:00:00+00:00')"
    )
    raw_connection.commit()

    assert apply_migrations(raw_connection, clock=CLOCK) == [
        7,
        8,
        9,
        10,
        11,
        12,
        13,
        14,
        15,
        16,
        17,
        18,
        19,
        20,
        21,
        22,
        23,
        24,
        25,
        26,
        27,
        28,
        29,
        30,
        31,
        32,
        33,
        34,
        35,
        36,
        37,
        38,
        39,
        40,
        41,
        42,
        43,
        44,
        45,
        46,
        47,
        48,
    ]

    assert list(raw_connection.execute("PRAGMA foreign_key_check")) == []
    for table in ("invoices", "invoice_lines", "payments", "credit_notes"):
        count = raw_connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        assert count == 1, table
    row = raw_connection.execute(
        "SELECT total_cents, paid_cents, credited_cents FROM invoices WHERE id = 'inv-1'"
    ).fetchone()
    assert tuple(row) == (124000, 1000, 500)


def test_a_void_invoice_does_not_block_the_same_period(raw_connection: sqlite3.Connection) -> None:
    apply_migrations(raw_connection, clock=CLOCK)
    insert = (
        "INSERT INTO invoices (id, number, subject_kind, subject_id, period_start, period_end, "
        "status, issued_on, total_cents, paid_cents, created_at, credited_cents) VALUES "
        "(?, ?, 'contract', 'ctr-1', '2026-05-01', '2026-06-01', ?, '2026-05-01', 100, 0, "
        "'2026-05-01T08:00:00+00:00', 0)"
    )
    raw_connection.execute(insert, ("inv-1", "INV-1", "void"))
    raw_connection.execute(insert, ("inv-2", "INV-2", "issued"))
    raw_connection.commit()
    with pytest.raises(sqlite3.IntegrityError):
        raw_connection.execute(insert, ("inv-3", "INV-3", "issued"))
