"""Days a berth stood empty, and what they were worth.

Occupancy gives one number for the yard. This report has to give the hole per berth, because a
berth with a fortnight between every boat and a berth that sat out the season are different
problems that add up to the same total.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.domain.reports.gaps import build_gap_report
from sliphaven.periods import DateRange
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_an_empty_berth_is_all_gap(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_gap_report(connection, clock, MAY)
    assert found.rows
    assert all(row.gap_days == row.open_days for row in found.rows)
    assert found.gap_days == sum(row.open_days for row in found.rows)
    assert all(row.closed_share == 0 for row in found.rows)


def test_a_full_month_on_one_berth_leaves_no_gap_there(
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
        period=DateRange(date(2026, 4, 1), date(2026, 7, 1)),
    )
    found = build_gap_report(connection, clock, MAY)
    full = next(row for row in found.rows if row.berth_code == yard["berth"].code)  # type: ignore[attr-defined]
    assert full.gap_days == 0
    assert full.gaps == 0
    assert full.closed_share == Decimal("1.000")


def test_a_booking_that_covers_half_the_month_leaves_the_rest_empty(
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
        period=DateRange(date(2026, 5, 1), date(2026, 5, 16)),
    )
    found = build_gap_report(connection, clock, MAY)
    half = next(row for row in found.rows if row.berth_code == yard["berth"].code)  # type: ignore[attr-defined]
    assert half.gap_days == 16
    assert half.gaps == 0
    assert half.closed_share < 1


def test_the_empty_days_are_priced_at_the_class_tariff(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_gap_report(connection, clock, MAY)
    assert found.lost == type(found.lost)(found.daily_rate.cents * found.gap_days)


def test_a_berth_out_of_service_is_not_a_gap(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.spec.enums import BerthStatus
    from sliphaven.store.repositories.berths import BerthRepository

    repository = BerthRepository(connection, clock)
    repository.set_status(yard["berth"].id, BerthStatus.OUT_OF_SERVICE, actor="ops")  # type: ignore[attr-defined]
    found = build_gap_report(connection, clock, MAY)
    assert yard["berth"].code not in {row.berth_code for row in found.rows}  # type: ignore[attr-defined]


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "gaps", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["gap_days"] == sum(row["gap_days"] for row in payload["berths"])
    assert payload["lost_cents"] == payload["daily_rate_cents"] * payload["gap_days"]
