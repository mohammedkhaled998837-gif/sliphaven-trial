"""Owners who left when their contract ended.

A marina grows by keeping the boats it has. The churn report is the other half of the renewals list:
what ended and was not followed by another contract for the same boat, and what those berths billed
while the boats were still there.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.churn import build_churn_report
from sliphaven.periods import DateRange
from tests import factories

YEAR = DateRange(date(2026, 1, 1), date(2027, 1, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_a_contract_that_ended_with_no_renewal_is_churn(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    found = build_churn_report(connection, YEAR)
    assert found.ended == 1
    assert len(found.rows) == 1
    assert found.rows[0].owner_name == yard["owner"].name  # type: ignore[attr-defined]
    assert found.rate == 1


def test_a_boat_that_took_another_contract_did_not_leave(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 11, 1), date(2027, 5, 1)),
    )
    found = build_churn_report(connection, YEAR)
    assert found.ended == 1
    assert found.rows == ()
    assert found.rate == 0


def test_the_billed_money_travels_with_the_berth(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.spec.enums import RateUnit

    monthly = factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )
    factories.make_contract(
        connection,
        clock,
        owner=monthly["owner"],  # type: ignore[arg-type]
        vessel=monthly["vessel"],  # type: ignore[arg-type]
        berth=monthly["berth"],  # type: ignore[arg-type]
        plan=monthly["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 6, 1)), actor="ops"
    )
    found = build_churn_report(connection, YEAR)
    assert found.left.cents > 0
    assert found.left == found.rows[0].billed


def test_a_window_with_no_contract_ending_has_no_churn(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_churn_report(connection, DateRange(date(2027, 1, 1), date(2027, 2, 1)))
    assert found.ended == 0
    assert found.rows == ()
    assert found.rate == 0
    assert found.left.is_zero


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(
        ["report", "churn", "--from", "2026-01-01", "--to", "2027-01-01"], db=cli_yard["db"]
    )[1]
    assert payload["left_count"] == len(payload["owners"])
    assert payload["left_cents"] == sum(row["billed_cents"] for row in payload["owners"])
    assert 0 <= float(payload["churn"]) <= 1
