"""Money the marina took off a bill, and why.

A credit note reduces the debt before anybody pays it, so it is neither a write-off nor a refund.
The report has to name the invoice, the owner and the reason, and group the reasons so a marina that
keeps crediting the same thing is told.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.credit_notes import build_credit_note_report
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from tests import factories

MAY = month_bounds(2026, 5)


@pytest.fixture()
def billed(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    from sliphaven.domain.invoicing.run import bill_contracts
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
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return {"yard": yard, "invoice_id": run.created[0].invoice_id}


def test_a_quiet_month_has_no_notes(connection: sqlite3.Connection, clock, billed) -> None:  # type: ignore[no-untyped-def]
    found = build_credit_note_report(connection, MAY)
    assert found.rows == ()
    assert found.total.is_zero
    assert found.by_reason() == {}


def test_a_credit_note_is_listed_with_its_reason(
    connection: sqlite3.Connection, clock, billed
) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository

    CreditNoteRepository(connection, clock).issue(
        invoice_id=str(billed["invoice_id"]),
        amount=Money.parse("240.00"),
        reason="the pump was down for a week",
        issued_on=date(2026, 5, 12),
        actor="ops",
    )
    found = build_credit_note_report(connection, MAY)
    assert found.count == 1
    row = found.rows[0]
    assert row.amount == Money.parse("240.00")
    assert row.reason == "the pump was down for a week"
    assert row.owner_name == billed["yard"]["owner"].name  # type: ignore[index]
    assert row.invoice_number.startswith("INV-")
    assert found.total == Money.parse("240.00")


def test_two_notes_with_the_same_reason_are_grouped(
    connection: sqlite3.Connection, clock, billed
) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository

    for amount in ("100.00", "50.00"):
        CreditNoteRepository(connection, clock).issue(
            invoice_id=str(billed["invoice_id"]),
            amount=Money.parse(amount),
            reason="the pump was down for a week",
            issued_on=date(2026, 5, 12),
            actor="ops",
        )
    found = build_credit_note_report(connection, MAY)
    assert found.by_reason() == {"the pump was down for a week": Money.parse("150.00")}


def test_a_note_outside_the_window_is_not_counted(
    connection: sqlite3.Connection, clock, billed
) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository

    CreditNoteRepository(connection, clock).issue(
        invoice_id=str(billed["invoice_id"]),
        amount=Money.parse("100.00"),
        reason="goodwill",
        issued_on=date(2026, 5, 12),
        actor="ops",
    )
    assert (
        build_credit_note_report(connection, DateRange(date(2026, 7, 1), date(2026, 8, 1))).count
        == 0
    )


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "credit-notes", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["count"] == len(payload["notes"])
    assert payload["total_cents"] == sum(row["amount_cents"] for row in payload["notes"])
    assert sum(payload["by_reason"].values()) == payload["total_cents"]
