"""One month against the same month a year earlier.

A marina's season is a shape, so the comparison has to line up the same calendar month, keep the
change signed, and say nothing rather than divide by zero when last year had nothing in it.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.compare import build_compare_report, same_month_last_year
from sliphaven.periods import DateRange, month_bounds
from tests import factories

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_the_earlier_window_is_the_same_calendar_month_a_year_before() -> None:
    assert same_month_last_year(MAY) == DateRange(date(2025, 5, 1), date(2025, 6, 1))


def test_a_december_window_looks_back_to_the_previous_december() -> None:
    earlier = same_month_last_year(month_bounds(2026, 12))
    assert earlier == DateRange(date(2025, 12, 1), date(2026, 1, 1))


def test_a_quiet_pair_reports_zero_and_does_not_divide(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_compare_report(connection, clock, MAY, same_month_last_year(MAY))
    assert found.measures
    assert all(measure.this_year.is_zero for measure in found.measures)
    assert all(measure.share == 0 for measure in found.measures)
    assert found.moved == ()


def test_the_change_is_signed_against_last_year(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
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
    )
    bill_contracts(connection, clock, period=MAY, actor="ops")
    found = build_compare_report(connection, clock, MAY, same_month_last_year(MAY))
    billed = next(measure for measure in found.measures if measure.name == "billed")
    assert billed.this_year.cents > 0
    assert billed.last_year.is_zero
    assert billed.change == billed.this_year
    assert billed in found.moved


def test_occupancy_is_compared_as_berth_days(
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
    )
    found = build_compare_report(connection, clock, MAY, same_month_last_year(MAY))
    assert found.occupied_days > 0
    assert found.occupied_days_last == 0


def test_the_command_reads_the_comparison(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "compare", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["last"].startswith("2025-05")
    for measure in payload["measures"]:
        assert measure["change_cents"] == measure["this_cents"] - measure["last_cents"]
