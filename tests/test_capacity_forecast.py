"""How full the yard is already booked to be.

The occupancy report looks back. The bookings the marina already holds look forward, and the number
that matters is the one nobody can change: what is sold and what the rest is worth.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.capacity_forecast import build_forecast, forecast_window
from sliphaven.money import Money
from sliphaven.periods import DateRange
from tests import factories

RATE = Money.parse("30.00")


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def test_the_forecast_covers_the_months_asked_for(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_forecast(connection, clock, starting=date(2026, 5, 1), months=3, daily_rate=RATE)
    assert [row.month for row in found.months] == ["2026-05", "2026-06", "2026-07"]
    assert all(row.capacity_days > 0 for row in found.months)


def test_an_empty_yard_is_entirely_free_and_priced(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    found = build_forecast(connection, clock, starting=date(2026, 5, 1), months=2, daily_rate=RATE)
    assert found.booked_days == 0
    assert found.free_days == sum(row.capacity_days for row in found.months)
    assert found.worth == Money(RATE.cents * found.free_days)


def test_a_booked_contract_reduces_the_free_days(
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
        period=DateRange(date(2026, 5, 1), date(2026, 7, 1)),
    )
    found = build_forecast(connection, clock, starting=date(2026, 5, 1), months=2, daily_rate=RATE)
    assert found.booked_days > 0
    may = found.months[0]
    assert may.booked_days > 0
    assert may.free_days == may.capacity_days - may.booked_days


def test_the_fullest_month_is_the_one_with_the_most_sold(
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
        period=DateRange(date(2026, 5, 1), date(2026, 6, 1)),
    )
    found = build_forecast(connection, clock, starting=date(2026, 5, 1), months=2, daily_rate=RATE)
    assert found.fullest is not None
    assert found.fullest.month == "2026-05"


def test_the_window_spans_every_month_covered(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    window = forecast_window(date(2026, 11, 1), 3)
    assert window.start == date(2026, 11, 1)
    assert window.end == date(2027, 2, 1)


def test_the_command_reads_the_forecast(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "capacity-forecast", "--months", "2"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 2
    assert payload["free_days"] == sum(row["free_days"] for row in payload["months"])
    assert payload["worth_cents"] == sum(row["worth_cents"] for row in payload["months"])
