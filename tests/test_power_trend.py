"""Electricity month by month.

One month says what the meters read. The series says whether the tariff's allowance is being eaten
through month after month, which is the number that decides next season's allowance.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.power import power_series
from sliphaven.periods import DateRange, month_bounds
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _contract(connection: sqlite3.Connection, clock, yard: dict[str, object]) -> object:  # type: ignore[no-untyped-def]
    return factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
    )


def test_a_quiet_window_is_one_row_per_month(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    series = power_series(connection, months=3, ending=month_bounds(2026, 5))
    assert [row.month for row in series] == ["2026-03", "2026-04", "2026-05"]
    assert all(row.metered_kwh_milli == 0 for row in series)
    assert all(row.revenue.is_zero for row in series)


def test_a_reading_lands_in_the_month_it_was_taken(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.store.repositories.meters import MeterRepository

    contract = _contract(connection, clock, yard)
    MeterRepository(connection, clock).record(
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contract_id=contract.id,  # type: ignore[attr-defined]
        read_on=date(2026, 5, 20),
        kwh_milli=42_000,
        actor="ops",
    )
    series = power_series(connection, months=3, ending=month_bounds(2026, 5))
    assert series[-1].metered_kwh_milli == 42_000
    assert series[0].metered_kwh_milli == 0
    assert series[1].metered_kwh_milli == 0


def test_the_gap_is_what_the_allowance_left_unbilled(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.store.repositories.meters import MeterRepository

    contract = _contract(connection, clock, yard)
    MeterRepository(connection, clock).record(
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contract_id=contract.id,  # type: ignore[attr-defined]
        read_on=date(2026, 5, 20),
        kwh_milli=42_000,
        actor="ops",
    )
    row = power_series(connection, months=1, ending=month_bounds(2026, 5))[0]
    assert row.given_away_kwh_milli == max(0, row.metered_kwh_milli - row.billed_kwh_milli)
    assert row.given_away_kwh_milli >= 0


def test_the_series_ends_with_the_month_it_was_asked_for(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    series = power_series(connection, months=2, ending=month_bounds(2026, 1))
    assert [row.month for row in series] == ["2025-12", "2026-01"]


def test_the_command_reads_the_trend(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "power-trend", "--months", "3"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 3
    for row in payload["months"]:
        assert row["given_away_kwh_milli"] == max(
            0, row["metered_kwh_milli"] - row["billed_kwh_milli"]
        )
        assert row["revenue_cents"] >= 0
