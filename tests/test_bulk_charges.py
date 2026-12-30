"""A sheet of charges applied to a month of invoices.

A storm damages a dozen berths and the office types the same charge a dozen times. The sheet is read
and checked whole first, so a row that does not make sense refuses the file rather than leaving half
of it applied and nobody sure which half.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.bulk_charges import apply_charges, parse_charge_sheet
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.enums import ChargeKind
from tests import factories

SHEET = "invoice,kind,description,amount\nINV-1,adjustment,broken cleat,120.00\n"


def test_a_good_sheet_is_read_line_by_line() -> None:
    rows = parse_charge_sheet(SHEET)
    assert len(rows) == 1
    assert rows[0].line == 2
    assert rows[0].invoice == "INV-1"
    assert rows[0].kind is ChargeKind.ADJUSTMENT
    assert rows[0].description == "broken cleat"
    assert rows[0].amount == Money.parse("120.00")


def test_a_missing_column_refuses_the_file() -> None:
    with pytest.raises(ValidationError):
        parse_charge_sheet("invoice,kind,description\nINV-1,adjustment,cleat\n")


def test_a_row_without_an_invoice_names_its_line() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_charge_sheet("invoice,kind,description,amount\n,adjustment,cleat,10.00\n")
    assert refused.value.details["line"] == 2


def test_a_row_without_a_description_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_charge_sheet("invoice,kind,description,amount\nINV-1,adjustment,,10.00\n")


def test_a_kind_the_marina_does_not_use_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_charge_sheet("invoice,kind,description,amount\nINV-1,berthing,cleat,10.00\n")


def test_a_charge_of_nothing_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_charge_sheet("invoice,kind,description,amount\nINV-1,adjustment,cleat,0.00\n")


def test_an_empty_sheet_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_charge_sheet("invoice,kind,description,amount\n")


@pytest.fixture()
def billed(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.periods import DateRange
    from sliphaven.spec.enums import RateUnit

    yard = factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
    )
    run = bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 6, 1)), actor="ops"
    )
    return {"yard": yard, "number": run.created[0].invoice_number}


def test_a_dry_run_writes_nothing(connection: sqlite3.Connection, clock, billed) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.invoices import InvoiceRepository

    rows = parse_charge_sheet(
        f"invoice,kind,description,amount\n{billed['number']},adjustment,broken cleat,120.00\n"
    )
    before = InvoiceRepository(connection, clock).list_all()[0].total
    result = apply_charges(connection, clock, rows, actor="ops", on=date(2026, 5, 20), dry_run=True)
    assert result.dry_run
    assert result.count == 1
    assert result.total == Money.parse("120.00")
    assert InvoiceRepository(connection, clock).list_all()[0].total == before


def test_the_charges_land_on_their_invoices(connection: sqlite3.Connection, clock, billed) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.invoices import InvoiceRepository

    rows = parse_charge_sheet(
        f"invoice,kind,description,amount\n{billed['number']},adjustment,broken cleat,120.00\n"
    )
    before = InvoiceRepository(connection, clock).list_all()[0].total
    result = apply_charges(connection, clock, rows, actor="ops", on=date(2026, 5, 20))
    after = InvoiceRepository(connection, clock).list_all()[0].total
    assert not result.dry_run
    assert after == before + Money.parse("120.00")


def test_one_unknown_invoice_refuses_the_whole_sheet(
    connection: sqlite3.Connection, clock, billed
) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.invoices import InvoiceRepository

    rows = parse_charge_sheet(
        f"invoice,kind,description,amount\n{billed['number']},adjustment,cleat,120.00\n"
        "INV-9999,adjustment,cleat,80.00\n"
    )
    before = InvoiceRepository(connection, clock).list_all()[0].total
    with pytest.raises(ValidationError):
        apply_charges(connection, clock, rows, actor="ops", on=date(2026, 5, 20))
    assert InvoiceRepository(connection, clock).list_all()[0].total == before


def test_the_command_reads_a_sheet(cli_yard: dict[str, object], tmp_path) -> None:  # type: ignore[no-untyped-def]
    from tests.cli_runner import invoke_json
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=cli_yard["db"])[1]["invoices"][0]["number"])
    sheet = tmp_path / "charges.csv"
    sheet.write_text(f"invoice,kind,description,amount\n{number},adjustment,cleat,120.00\n")
    payload = invoke_json(
        ["invoice", "charges", "--from-file", str(sheet), "--dry-run"], db=cli_yard["db"]
    )[1]
    assert payload["dry_run"] is True
    assert payload["count"] == 1
    assert payload["total_cents"] == 12000
