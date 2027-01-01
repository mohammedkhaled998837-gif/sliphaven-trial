"""Shared fixtures: a migrated database and a clock pinned to one instant."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.periods import DateRange
from sliphaven.spec.enums import RateUnit
from sliphaven.store.connection import connect
from sliphaven.store.migrations import apply_migrations
from tests.desk_day import desk_day

__all__ = ["desk_day"]

OPENING_DAY = datetime(2026, 5, 1, 8, 0, tzinfo=timezone.utc)


@pytest.fixture()
def clock() -> FixedClock:
    return FixedClock(OPENING_DAY)


@pytest.fixture()
def connection(tmp_path: Path, clock: FixedClock) -> Iterator[sqlite3.Connection]:
    opened = connect(tmp_path / "marina.db")
    apply_migrations(opened, clock=clock)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture()
def raw_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """An empty database, for tests that drive the migrations themselves."""
    opened = connect(tmp_path / "empty.db")
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock) -> dict[str, object]:
    """A marina with one dock, two berths, an owner, a vessel and two tariffs."""
    from tests import factories

    stack = factories.make_yard(connection, clock, plan_code="MED-NIGHT")
    second = factories.make_berth(connection, clock, stack["dock"], code="A2")
    monthly = factories.make_plan(
        connection, clock, code="MED-MONTH", unit=RateUnit.MONTH, amount="1240.00"
    )
    return {
        **stack,
        "second": second,
        "other": second,
        "monthly": monthly,
        "nightly": stack["plan"],
    }


@pytest.fixture()
def cli_yard(tmp_path: Path) -> dict[str, object]:
    """A marina built through the real command line, for the CLI tests."""
    from tests.cli_yard import build_yard

    return build_yard(tmp_path / "marina.db")


@pytest.fixture()
def plain_yard(connection: sqlite3.Connection, clock: FixedClock):
    """The default marina, its dock, berth, owner, vessel and tariff."""
    from tests import factories

    return connection, clock, factories.make_yard(connection, clock)


@pytest.fixture()
def billed_owner(connection: sqlite3.Connection, clock: FixedClock) -> dict[str, object]:
    """One owner under a running monthly contract, with the tariff to bill them."""
    from tests import factories

    stack = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(
        connection,
        clock,
        stack,
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    return {**stack, "contract": contract}
