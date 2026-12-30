"""Berths whose meters have not been read.

Power is the one charge that comes off a reading. A contract that runs a month with no reading is a
month the marina cannot bill, so the list has to name the berths the dock has to visit and be quiet
about the ones that were read.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.reports.meter_gap import build_meter_gap, unread_value
from sliphaven.periods import DateRange
from tests import factories


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _running(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    ends: date = date(2027, 5, 1),
) -> object:
    return factories.make_contract(
        connection,
        clock,
        owner=yard["owner"],  # type: ignore[arg-type]
        vessel=yard["vessel"],  # type: ignore[arg-type]
        berth=yard["berth"],  # type: ignore[arg-type]
        plan=yard["plan"],  # type: ignore[arg-type]
        period=DateRange(date(2026, 5, 1), ends),
    )


def _read(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    contract_id: str,
    on: date,
) -> None:
    from sliphaven.store.repositories.meters import MeterRepository

    MeterRepository(connection, clock).record(
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        contract_id=contract_id,
        read_on=on,
        kwh_milli=12_000,
        actor="ops",
    )


def test_a_contract_that_was_never_read_is_listed(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = _running(connection, clock, yard)
    found = build_meter_gap(connection, on=date(2026, 6, 1))
    assert found.count == 1
    assert found.rows[0].contract_id == contract.id  # type: ignore[attr-defined]
    assert found.rows[0].last_read_on is None
    assert found.never_read == found.rows


def test_a_recent_reading_keeps_the_berth_off_the_list(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = _running(connection, clock, yard)
    _read(connection, clock, yard, contract_id=contract.id, on=date(2026, 5, 25))  # type: ignore[attr-defined]
    found = build_meter_gap(connection, on=date(2026, 6, 1))
    assert found.count == 0
    assert found.never_read == ()


def test_a_reading_older_than_the_window_puts_the_berth_back(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = _running(connection, clock, yard)
    _read(connection, clock, yard, contract_id=contract.id, on=date(2026, 5, 2))  # type: ignore[attr-defined]
    found = build_meter_gap(connection, on=date(2026, 6, 10), days=31)
    assert found.count == 1
    assert found.rows[0].last_read_on == date(2026, 5, 2)
    assert found.rows[0].days_since(date(2026, 6, 10)) == 39


def test_a_contract_that_has_ended_is_not_the_docks_problem(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _running(connection, clock, yard, ends=date(2026, 5, 15))
    found = build_meter_gap(connection, on=date(2026, 6, 1))
    assert found.count == 0


def test_the_allowance_on_unread_berths_is_priced(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.money import Money

    _running(connection, clock, yard)
    found = build_meter_gap(connection, on=date(2026, 6, 1))
    allowance = found.rows[0].included_kwh_milli
    assert allowance >= 0
    assert unread_value(found.rows, 250) == Money(allowance * 250 // 1000)


def test_the_command_reads_the_gap(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    payload = invoke_json(["report", "meter-gap", "--days", "10"], db=cli_yard["db"])[1]
    assert payload["days"] == 10
    assert payload["count"] == len(payload["berths"])
    assert payload["never_read"] <= payload["count"]
    for row in payload["berths"]:
        assert row["last_read_on"] is None or row["days_since"] >= 10
