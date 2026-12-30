"""A meter counts up, and a reading that goes backwards is a typo.

A reading lower than the one before it under-bills every unit between the two, and
the office does not see it until the boat leaves. Both meters refuse it, name both
readings, and leave the store as it was.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.water import WaterReadingRepository
from tests.cli_runner import invoke_json, invoke_streams
from tests.cli_yard import live_contract


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    """A marina with a running contract, which is what a reading hangs on."""
    return connection, clock, billed_owner


def agreement(connection: sqlite3.Connection) -> str:
    row = connection.execute("SELECT id FROM contracts LIMIT 1").fetchone()
    assert row is not None
    return str(row["id"])


def test_a_lower_power_reading_is_refused(yard) -> None:
    connection, clock, stack = yard
    berth = str(stack["berth"].id)  # type: ignore[attr-defined]
    contract = agreement(connection)
    readings = MeterRepository(connection, clock)
    readings.record(
        berth_id=berth,
        read_on=date(2026, 6, 1),
        kwh_milli=51_000,
        contract_id=contract,
        actor="ops",
    )
    with pytest.raises(ConflictError, match="cannot be lower"):
        readings.record(
            berth_id=berth,
            read_on=date(2026, 6, 8),
            kwh_milli=15_000,
            contract_id=contract,
            actor="ops",
        )
    assert [reading.kwh_milli for reading in readings.list_for_contract(contract)] == [51_000]


def test_an_equal_reading_is_allowed(yard) -> None:
    """A boat that used nothing reads the same number twice."""
    connection, clock, stack = yard
    berth = str(stack["berth"].id)  # type: ignore[attr-defined]
    contract = agreement(connection)
    readings = MeterRepository(connection, clock)
    readings.record(
        berth_id=berth,
        read_on=date(2026, 6, 1),
        kwh_milli=51_000,
        contract_id=contract,
        actor="ops",
    )
    again = readings.record(
        berth_id=berth,
        read_on=date(2026, 6, 8),
        kwh_milli=51_000,
        contract_id=contract,
        actor="ops",
    )
    assert again.kwh_milli == 51_000


def test_a_lower_water_reading_is_refused(yard) -> None:
    connection, clock, stack = yard
    berth = str(stack["berth"].id)  # type: ignore[attr-defined]
    contract = agreement(connection)
    water = WaterReadingRepository(connection, clock)
    water.record(
        berth_id=berth, read_on=date(2026, 6, 1), litres=4_000, contract_id=contract, actor="ops"
    )
    with pytest.raises(ConflictError, match="cannot be lower"):
        water.record(
            berth_id=berth, read_on=date(2026, 6, 8), litres=400, contract_id=contract, actor="ops"
        )


def test_the_command_refuses_a_reading_that_goes_backwards(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)  # type: ignore[arg-type]
    berth = str(cli_yard["berth"])
    assert (
        invoke_streams(
            [
                "meter",
                "record",
                "--berth",
                berth,
                "--contract",
                contract,
                "--on",
                "2026-06-01",
                "--kwh",
                "51",
            ],
            db=db,
        )[0]
        == 0
    )
    status, _, errors = invoke_streams(
        [
            "meter",
            "record",
            "--berth",
            berth,
            "--contract",
            contract,
            "--on",
            "2026-06-08",
            "--kwh",
            "15",
        ],
        db=db,
    )
    assert status == 1
    assert "state.conflict" in errors
    assert "cannot be lower" in errors
    listed = invoke_json(["meter", "list", "--contract", contract], db=db)[1]
    assert [row["kwh_milli"] for row in listed["readings"]] == [51_000]


def test_a_reading_outside_the_agreement_is_refused(yard) -> None:
    """Units used before the season or after it can never be billed, so they are refused."""
    connection, clock, stack = yard
    berth = str(stack["berth"].id)  # type: ignore[attr-defined]
    contract = agreement(connection)
    readings = MeterRepository(connection, clock)
    for day in (date(2026, 1, 1), date(2027, 6, 1)):
        with pytest.raises(ValidationError, match="inside the agreement's own period"):
            readings.record(
                berth_id=berth, read_on=day, kwh_milli=5_000, contract_id=contract, actor="ops"
            )
    water = WaterReadingRepository(connection, clock)
    with pytest.raises(ValidationError, match="inside the agreement's own period"):
        water.record(
            berth_id=berth, read_on=date(2026, 1, 1), litres=400, contract_id=contract, actor="ops"
        )
