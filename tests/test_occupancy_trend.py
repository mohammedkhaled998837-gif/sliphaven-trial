"""How full the yard was, month by month.

A single window answers how full the yard was. The series answers whether the season filled late,
which is the difference between a dock that needs a price rise and one that needs a waiting list.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.occupancy import occupancy_series
from sliphaven.periods import month_bounds
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_an_empty_yard_still_has_capacity_in_every_month(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    series = occupancy_series(connection, clock, months=3, ending=month_bounds(2026, 5))
    assert [row.month for row in series] == ["2026-03", "2026-04", "2026-05"]
    assert all(row.occupied_days == 0 for row in series)
    assert all(row.capacity_days > 0 for row in series)
    assert all(row.utilisation == 0 for row in series)


def test_a_contract_shows_up_in_the_months_it_covers(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.periods import DateRange

    factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), date(2026, 7, 1)),
    )
    series = occupancy_series(connection, clock, months=3, ending=month_bounds(2026, 6))
    by_month = {row.month: row for row in series}
    assert by_month["2026-05"].occupied_days > 0
    assert by_month["2026-06"].occupied_days > 0
    assert by_month["2026-04"].occupied_days == 0


def test_the_series_is_oldest_first_across_a_year_boundary(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    series = occupancy_series(connection, clock, months=2, ending=month_bounds(2026, 1))
    assert [row.month for row in series] == ["2025-12", "2026-01"]


def test_utilisation_is_bounded_by_the_capacity_of_its_own_month(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    series = occupancy_series(connection, clock, months=2, ending=month_bounds(2026, 5))
    for row in series:
        assert 0 <= row.utilisation <= 100
        assert row.occupied_days <= row.capacity_days


def test_the_command_reads_the_trend(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "occupancy-trend", "--months", "3"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 3
    for row in payload["months"]:
        assert row["occupied_days"] <= row["capacity_days"]
