"""Importing a bank statement: match by invoice number, report the rest."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.importing.csv_files import parse_day
from sliphaven.domain.importing.payments import import_payments
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import RateUnit
from sliphaven.store.repositories.invoices import InvoiceRepository
from tests import factories
from tests.cli_runner import invoke, ok
from tests.cli_yard import sent_on_the_first

PERIOD = DateRange(date(2026, 5, 1), date(2026, 11, 1))


@pytest.fixture()
def billed(connection: sqlite3.Connection, clock: FixedClock, tmp_path: Path):
    """One marina with two invoices raised, and a file to import."""
    marina = factories.make_marina(connection, clock)
    dock = factories.make_dock(connection, clock, marina)
    plan = factories.make_plan(
        connection, clock, code="MED-MONTH", unit=RateUnit.MONTH, amount="1240.00"
    )
    for code in ("A1", "A2"):
        berth = factories.make_berth(connection, clock, dock, code=code)
        owner = factories.make_owner(connection, clock, name=f"Owner {code}")
        vessel = factories.make_vessel(
            connection, clock, owner, name=f"Boat {code}", registration=f"US-{code}"
        )
        factories.make_contract(
            connection, clock, owner=owner, vessel=vessel, berth=berth, plan=plan, period=PERIOD
        )
    bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 6, 1)), actor="ops"
    )
    return connection, clock, tmp_path / "bank.csv"


def write(path: Path, rows: list[str]) -> Path:
    path.write_text("date,amount,reference,method\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_a_row_settles_the_invoice_its_reference_names(billed):
    connection, clock, path = billed
    write(path, ["2026-05-31,1240.00,INV-2026-0001,transfer"])
    result = import_payments(connection, clock, path, actor="ops")
    assert (result.created_count, result.failure_count) == (1, 0)
    invoice = InvoiceRepository(connection, clock).list_all()[0]
    assert invoice.paid == Money.parse("1240.00")
    assert invoice.outstanding.is_zero


def test_the_reference_only_has_to_contain_the_number(billed):
    connection, clock, path = billed
    write(path, ["31/05/2026,1240.00,BGC INV-2026-0001 FISHER,transfer"])
    assert import_payments(connection, clock, path, actor="ops").created_count == 1


def test_an_unknown_reference_fails_only_its_own_row(billed):
    connection, clock, path = billed
    write(
        path,
        [
            "2026-05-31,1240.00,INV-2026-0001,transfer",
            "2026-05-31,10.00,NO-SUCH-INVOICE,transfer",
        ],
    )
    result = import_payments(connection, clock, path, actor="ops")
    assert (result.created_count, result.failure_count) == (1, 1)
    assert result.failures[0].line == 3
    assert result.failures[0].code == "input.not_found"


def test_an_overpayment_is_refused_for_that_row(billed):
    connection, clock, path = billed
    write(path, ["2026-05-31,9999.00,INV-2026-0001,transfer"])
    result = import_payments(connection, clock, path, actor="ops")
    assert result.created_count == 0
    assert result.failures[0].code == "state.conflict"


def test_a_dry_run_writes_nothing(billed):
    connection, clock, path = billed
    write(path, ["2026-05-31,1240.00,INV-2026-0001,transfer"])
    entries_before = connection.execute("SELECT count(*) FROM ledger_entries").fetchone()[0]
    result = import_payments(connection, clock, path, actor="ops", dry_run=True)
    assert result.created_count == 1 and result.dry_run
    assert InvoiceRepository(connection, clock).list_all()[0].paid.is_zero
    assert connection.execute("SELECT count(*) FROM ledger_entries").fetchone()[0] == entries_before
    assert connection.execute("SELECT count(*) FROM payments").fetchone()[0] == 0


def test_the_default_method_is_a_transfer(billed):
    connection, clock, path = billed
    write(path, ["2026-05-31,1240.00,INV-2026-0001,"])
    import_payments(connection, clock, path, actor="ops")
    payment = connection.execute("SELECT method FROM payments").fetchone()[0]
    assert payment == "transfer"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-05-31", date(2026, 5, 31)),
        ("31/05/2026", date(2026, 5, 31)),
        ("31.05.2026", date(2026, 5, 31)),
    ],
)
def test_the_three_date_orders_a_bank_exports(raw: str, expected: date):
    assert parse_day(raw) == expected


def test_an_unreadable_date_says_so():
    with pytest.raises(ValidationError):
        parse_day("last Tuesday")


def test_the_counter_command_reports_a_partial_import(tmp_path: Path):
    db = tmp_path / "marina.db"
    ok(["demo", "seed"], db=db)
    ok(["invoice", "run", "--month", "2026-06"], db=db)
    sent_on_the_first(db)
    path = tmp_path / "bank.csv"
    write(path, ["2026-06-30,1240.00,INV-2026-0001,transfer", "2026-06-30,1.00,NOPE,transfer"])
    status, output = invoke(["import", "payments", "--file", str(path)], db=db)
    assert status == 1
    assert "1 row(s) failed" in output
