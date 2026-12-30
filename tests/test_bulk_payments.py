"""A bank statement read as payments against the marina's own invoices.

The office types the same transfer list into the tool one line at a time. The sheet is matched to
invoices before anything is written, so a statement with one line the marina cannot place is refused
whole rather than half-posted.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.bulk_payments import parse_payment_sheet, post_payments
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from tests import factories

SHEET = "invoice,amount,method,received_on,reference\nINV-1,100.00,transfer,2026-05-10,BK-1\n"


def test_a_good_statement_is_read_line_by_line() -> None:
    rows = parse_payment_sheet(SHEET)
    assert len(rows) == 1
    assert rows[0].line == 2
    assert rows[0].invoice == "INV-1"
    assert rows[0].amount == Money.parse("100.00")
    assert rows[0].method == "transfer"
    assert rows[0].received_on == date(2026, 5, 10)
    assert rows[0].reference == "BK-1"


def test_a_missing_column_refuses_the_statement() -> None:
    with pytest.raises(ValidationError):
        parse_payment_sheet("invoice,amount,method\nINV-1,100.00,transfer\n")


def test_a_row_without_a_method_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_payment_sheet(
            "invoice,amount,method,received_on,reference\nINV-1,10.00,,2026-05-10,\n"
        )


def test_a_row_with_an_unreadable_day_names_its_line() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_payment_sheet(
            "invoice,amount,method,received_on,reference\nINV-1,10.00,cash,yesterday,\n"
        )
    assert refused.value.details["line"] == 2


def test_a_payment_of_nothing_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_payment_sheet(
            "invoice,amount,method,received_on,reference\nINV-1,0.00,cash,2026-05-10,\n"
        )


def test_an_empty_statement_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_payment_sheet("invoice,amount,method,received_on,reference\n")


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


def test_a_dry_run_posts_nothing(connection: sqlite3.Connection, clock, billed) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.invoices import InvoiceRepository

    rows = parse_payment_sheet(
        f"invoice,amount,method,received_on,reference\n{billed['number']},100.00,transfer,2026-05-10,BK-1\n"
    )
    before = InvoiceRepository(connection, clock).list_all()[0].paid
    result = post_payments(connection, clock, rows, actor="ops", dry_run=True)
    assert result.dry_run
    assert result.count == 1
    assert InvoiceRepository(connection, clock).list_all()[0].paid == before


def test_the_payments_land_on_their_invoices(connection: sqlite3.Connection, clock, billed) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.invoices import InvoiceRepository

    rows = parse_payment_sheet(
        f"invoice,amount,method,received_on,reference\n{billed['number']},100.00,transfer,2026-05-10,BK-1\n"
    )
    result = post_payments(connection, clock, rows, actor="ops")
    after = InvoiceRepository(connection, clock).list_all()[0]
    assert not result.dry_run
    assert after.paid == Money.parse("100.00")
    assert result.total == Money.parse("100.00")


def test_one_unknown_invoice_refuses_the_whole_statement(
    connection: sqlite3.Connection, clock, billed
) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.invoices import InvoiceRepository

    rows = parse_payment_sheet(
        f"invoice,amount,method,received_on,reference\n{billed['number']},100.00,transfer,2026-05-10,BK-1\n"
        "INV-9999,50.00,transfer,2026-05-10,BK-2\n"
    )
    before = InvoiceRepository(connection, clock).list_all()[0].paid
    with pytest.raises(ValidationError):
        post_payments(connection, clock, rows, actor="ops")
    assert InvoiceRepository(connection, clock).list_all()[0].paid == before


def test_the_command_reads_a_statement(cli_yard: dict[str, object], tmp_path) -> None:  # type: ignore[no-untyped-def]
    from tests.cli_runner import invoke_json
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=cli_yard["db"])[1]["invoices"][0]["number"])
    sheet = tmp_path / "statement.csv"
    sheet.write_text(
        f"invoice,amount,method,received_on,reference\n{number},100.00,transfer,2026-05-10,BK-1\n"
    )
    payload = invoke_json(
        ["payment", "import", "--from-file", str(sheet), "--dry-run"], db=cli_yard["db"]
    )[1]
    assert payload["dry_run"] is True
    assert payload["count"] == 1
    assert payload["total_cents"] == 10000
