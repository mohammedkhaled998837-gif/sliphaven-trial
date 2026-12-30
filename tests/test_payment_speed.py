"""How long owners take to pay.

Collection says how much of a month's billing came in. This says how fast, so a marina being paid
the same amount later and later can see it before the arrears figure moves.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.payment_speed import build_speed_report
from sliphaven.periods import month_bounds
from tests import factories

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    from sliphaven.spec.enums import RateUnit

    return factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )


def _billed(connection: sqlite3.Connection, clock, yard: dict[str, object]) -> str:  # type: ignore[no-untyped-def]
    from sliphaven.domain.invoicing.run import bill_contracts

    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
    )
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return run.created[0].invoice_id or ""


def test_an_unpaid_invoice_counts_as_unpaid_not_as_slow(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _billed(connection, clock, yard)
    report = build_speed_report(connection, months=1, ending=MAY)
    row = report.months[0]
    assert row.invoices == 1
    assert row.settled == 0
    assert row.average_days == 0
    assert row.unpaid.cents > 0
    assert report.unpaid == row.unpaid


def test_a_settled_invoice_counts_its_days(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.money import Money
    from sliphaven.store.repositories.payments import PaymentRepository

    invoice_id = _billed(connection, clock, yard)
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("1240.00"),
        method="transfer",
        received_on=date(2026, 5, 21),
        reference=None,
        actor="ops",
    )
    report = build_speed_report(connection, months=1, ending=MAY)
    row = report.months[0]
    assert row.settled == 1
    assert row.unpaid.is_zero
    assert row.average_days > 0
    assert report.average_days == row.average_days


def test_the_series_ends_with_the_month_asked_for(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    report = build_speed_report(connection, months=3, ending=MAY)
    assert [row.month for row in report.months] == ["2026-03", "2026-04", "2026-05"]
    assert all(row.invoices == 0 for row in report.months[:2])


def test_a_month_with_nothing_issued_has_no_average(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    report = build_speed_report(connection, months=1, ending=month_bounds(2026, 1))
    assert report.months[0].average_days == Decimal(0)
    assert report.average_days == Decimal(0)


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "payment-speed", "--months", "2"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 2
    assert payload["unpaid_cents"] == sum(row["unpaid_cents"] for row in payload["months"])
    for row in payload["months"]:
        assert row["settled"] <= row["invoices"]
