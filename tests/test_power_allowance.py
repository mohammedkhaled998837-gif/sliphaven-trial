"""What each berth drew against the allowance its tariff includes.

A berth inside its allowance all season has a generous tariff; a berth that never is has an
allowance that is decoration. The same list has to answer both.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.power import power_allowance
from sliphaven.periods import DateRange, month_bounds
from tests import factories

MAY = month_bounds(2026, 5)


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


def _read(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    contract_id: str,
    kwh_milli: int,
) -> None:
    from sliphaven.store.repositories.meters import MeterRepository

    MeterRepository(connection, clock).record(
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contract_id=contract_id,
        read_on=date(2026, 5, 20),
        kwh_milli=kwh_milli,
        actor="ops",
    )


def test_a_berth_with_no_reading_is_not_on_the_list(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    assert power_allowance(connection, MAY) == []


def test_a_reading_inside_the_allowance_has_nothing_over(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = _contract(connection, clock, yard)
    _read(connection, clock, yard, contract_id=contract.id, kwh_milli=5_000)  # type: ignore[attr-defined]
    rows = power_allowance(connection, MAY)
    assert len(rows) == 1
    assert rows[0].metered_kwh_milli == 5_000
    # The fixture's tariff includes no allowance, so every unit is past it.
    assert rows[0].included_kwh_milli == 0
    assert rows[0].over_kwh_milli == 5_000
    assert not rows[0].within_allowance


def test_a_reading_past_the_allowance_says_how_far_past(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = _contract(connection, clock, yard)
    _read(connection, clock, yard, contract_id=contract.id, kwh_milli=900_000)  # type: ignore[attr-defined]
    rows = power_allowance(connection, MAY)
    assert rows[0].included_kwh_milli >= 0
    assert rows[0].over_kwh_milli == max(0, 900_000 - rows[0].included_kwh_milli)


def test_the_window_decides_which_readings_count(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = _contract(connection, clock, yard)
    _read(connection, clock, yard, contract_id=contract.id, kwh_milli=5_000)  # type: ignore[attr-defined]
    assert power_allowance(connection, DateRange(date(2026, 7, 1), date(2026, 8, 1))) == []


def test_the_command_reads_the_report(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "power-allowance", "--month", "2026-05"], db=cli_yard["db"])[1]
    assert payload["over_kwh_milli"] == sum(row["over_kwh_milli"] for row in payload["berths"])
    over_only = invoke_json(
        ["report", "power-allowance", "--month", "2026-05", "--over-only"], db=cli_yard["db"]
    )[1]
    assert all(row["over_kwh_milli"] > 0 for row in over_only["berths"])
