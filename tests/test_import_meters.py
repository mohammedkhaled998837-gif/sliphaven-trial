"""Importing the dock's meter readings: berth, day, consumption."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.importing.readings import import_readings, kwh_milli
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.store.repositories.meters import MeterRepository
from tests import factories
from tests.cli_runner import invoke, invoke_json, ok
from tests.cli_yard import build_yard, live_contract
from tests.scenarios import open_stay, yard_with_a_contract


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, tmp_path: Path):
    """One marina with a berth, a boat and a summer contract on it."""
    return (*yard_with_a_contract(connection, clock), tmp_path / "meters.csv")


def write(path: Path, rows: list[str]) -> Path:
    path.write_text("berth,date,kwh\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_a_reading_lands_on_the_contract_that_held_the_berth(yard):
    connection, clock, ids, path = yard
    write(path, ["A1,2026-05-31,123.45"])
    result = import_readings(connection, clock, path, actor="ops")
    assert (result.created_count, result.failure_count, result.skipped) == (1, 0, 0)
    reading = MeterRepository(connection, clock).list_for_contract(ids["contract"].id)[0]
    assert reading.kwh_milli == 123_450
    assert reading.read_on == date(2026, 5, 31)
    assert reading.stay_id is None


def test_a_dry_run_reports_without_writing(yard):
    connection, clock, ids, path = yard
    write(path, ["A1,2026-05-31,50"])
    result = import_readings(connection, clock, path, actor="ops", dry_run=True)
    assert result.created_count == 1
    assert result.summary() == "would create 1 reading"
    assert MeterRepository(connection, clock).list_for_contract(ids["contract"].id) == []


def test_the_same_file_can_be_run_twice(yard):
    connection, clock, _, path = yard
    write(path, ["A1,2026-05-31,50"])
    import_readings(connection, clock, path, actor="ops")
    again = import_readings(connection, clock, path, actor="ops")
    assert (again.created_count, again.skipped, again.failure_count) == (0, 1, 0)
    assert again.summary() == "created 0 readings, 1 already on file"


def test_a_berth_nobody_was_on_is_refused_with_its_line(yard):
    connection, clock, _, path = yard
    write(path, ["A1,2026-05-31,50", "A1,2026-12-31,50", "ZZ,2026-05-31,10"])
    result = import_readings(connection, clock, path, actor="ops")
    assert result.created_count == 1
    assert [failure.line for failure in result.failures] == [3, 4]
    assert result.failures[0].code == "input.not_found"
    assert result.failures[1].code == "input.not_found"


def test_a_reading_nobody_can_read_is_refused(yard):
    connection, clock, _, path = yard
    write(path, ["A1,2026-05-31,lots", "A1,2026-06-30,-5", "A1,2026-07-31,1.2345"])
    result = import_readings(connection, clock, path, actor="ops")
    assert result.created_count == 0
    assert [failure.code for failure in result.failures] == ["input.invalid"] * 3


def test_a_contract_and_a_stay_on_one_berth_refuse_the_row(yard):
    connection, clock, ids, path = yard
    open_stay(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 5, 2), date(2026, 5, 5)),
        plan=factories.make_plan(connection, clock),
    )
    write(path, ["A1,2026-05-02,10"])
    result = import_readings(connection, clock, path, actor="ops")
    assert result.created_count == 0
    assert "both a contract and a stay" in result.failures[0].reason


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0", 0), ("1", 1_000), ("12.5", 12_500), ("0,25", 250), ("1000", 1_000_000)],
)
def test_a_dial_reading_becomes_thousandths_of_a_kwh(raw: str, expected: int) -> None:
    assert kwh_milli(raw) == expected


@pytest.mark.parametrize("raw", ["", "abc", "-1", "1.0001"])
def test_a_dial_reading_that_makes_no_sense_is_refused(raw: str) -> None:
    with pytest.raises(ValidationError):
        kwh_milli(raw)


def test_readings_import_through_the_command_line(tmp_path: Path) -> None:
    yard_ids = build_yard(tmp_path / "marina.db", large_berth=False)
    db = yard_ids["db"]
    live_contract(db, yard_ids)
    path = write(tmp_path / "dock.csv", ["A1,2026-05-31,40", "ZZ,2026-05-31,1"])
    assert invoke(["import", "meters", "--file", str(path)], db=db)[0] == 1
    clean = write(tmp_path / "clean.csv", ["A1,2026-05-31,40"])
    ok(["import", "meters", "--file", str(clean)], db=db)
    payload = invoke_json(["import", "meters", "--file", str(clean)], db=db)[1]
    assert payload["created_count"] == 0
    assert payload["skipped"] == 1
