"""Suspending a season: the days the berth is held but not billed.

A suspension that falls outside the contract's own period moves no billable day,
so the only thing it can do is make the office believe a berth was released when
it was not. It is refused, with the contract's period and the window both named.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.periods import DateRange
from sliphaven.store.repositories.suspensions import SuspensionRepository
from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.cli_yard import live_contract


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    """The shared monthly contract, whose season runs from May to November."""
    return connection, clock, billed_owner


def contract_id(connection: sqlite3.Connection) -> str:
    row = connection.execute("SELECT id FROM contracts LIMIT 1").fetchone()
    assert row is not None
    return str(row["id"])


def test_a_window_inside_the_season_is_recorded(yard) -> None:
    connection, clock, _ids = yard
    record = SuspensionRepository(connection, clock).add(
        contract_id=contract_id(connection),
        period=DateRange(date(2026, 6, 1), date(2026, 6, 15)),
        reason="Engine out",
        actor="ops",
    )
    assert record.period.days == 14
    assert record.reason == "Engine out"


def test_a_window_outside_the_season_is_refused(yard) -> None:
    connection, clock, _ids = yard
    with pytest.raises(RuleViolation, match="inside the contract's own period"):
        SuspensionRepository(connection, clock).add(
            contract_id=contract_id(connection),
            period=DateRange(date(2026, 1, 1), date(2026, 2, 1)),
            reason="Engine out",
            actor="ops",
        )


def test_a_window_with_no_days_and_no_reason_is_refused(yard) -> None:
    connection, clock, _ids = yard
    repository = SuspensionRepository(connection, clock)
    with pytest.raises(ValidationError, match="at least one day"):
        repository.add(
            contract_id=contract_id(connection),
            period=DateRange(date(2026, 6, 1), date(2026, 6, 1)),
            reason="Engine out",
            actor="ops",
        )
    with pytest.raises(ValidationError, match="needs a reason"):
        repository.add(
            contract_id=contract_id(connection),
            period=DateRange(date(2026, 6, 1), date(2026, 6, 5)),
            reason="   ",
            actor="ops",
        )


def test_the_command_refuses_a_suspension_outside_the_season(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)  # type: ignore[arg-type]
    status, _, errors = invoke_streams(
        [
            "contract",
            "suspend",
            contract,
            "--start",
            "2026-01-01",
            "--end",
            "2026-02-01",
            "--reason",
            "Engine out",
        ],
        db=db,
    )
    assert status == 1
    assert "rule.rejected" in errors
    payload = invoke_json(["contract", "show", contract], db=db)[1]
    assert payload["suspensions"] == []
    body = ok(
        [
            "contract",
            "suspend",
            contract,
            "--start",
            "2026-06-01",
            "--end",
            "2026-06-15",
            "--reason",
            "Engine out",
        ],
        db=db,
    )
    assert "suspended from 2026-06-01" in body
