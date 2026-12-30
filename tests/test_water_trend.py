"""Water month by month.

A marina that reads the meters and never charges for the litres is losing money quietly. The series
has to put the litres read beside the litres charged so the gap shows up as a column.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.water import water_series
from sliphaven.periods import month_bounds
from tests import factories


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
    series = water_series(connection, months=3, ending=month_bounds(2026, 5))
    assert [row.month for row in series] == ["2026-03", "2026-04", "2026-05"]
    assert all(row.metered_litres == 0 for row in series)
    assert all(row.revenue.is_zero for row in series)


def test_a_reading_lands_in_its_own_month(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.store.repositories.water import WaterReadingRepository

    contract = _contract(connection, clock, yard)
    WaterReadingRepository(connection, clock).record(
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contract_id=contract.id,  # type: ignore[attr-defined]
        read_on=date(2026, 5, 20),
        litres=1200,
        actor="ops",
    )
    series = water_series(connection, months=3, ending=month_bounds(2026, 5))
    assert series[-1].metered_litres == 1200
    assert series[0].metered_litres == 0


def test_unbilled_litres_are_the_difference_and_never_negative(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.store.repositories.water import WaterReadingRepository

    contract = _contract(connection, clock, yard)
    WaterReadingRepository(connection, clock).record(
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contract_id=contract.id,  # type: ignore[attr-defined]
        read_on=date(2026, 5, 20),
        litres=1200,
        actor="ops",
    )
    row = water_series(connection, months=1, ending=month_bounds(2026, 5))[0]
    assert row.unbilled_litres == max(0, row.metered_litres - row.billed_litres)
    assert row.unbilled_litres >= 0


def test_the_series_crosses_the_year_in_order(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    series = water_series(connection, months=2, ending=month_bounds(2026, 1))
    assert [row.month for row in series] == ["2025-12", "2026-01"]


def test_the_command_reads_the_trend(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "water-trend", "--months", "2"], db=cli_yard["db"])[1]
    assert len(payload["months"]) == 2
    for row in payload["months"]:
        assert row["unbilled_litres"] == max(0, row["metered_litres"] - row["billed_litres"])
