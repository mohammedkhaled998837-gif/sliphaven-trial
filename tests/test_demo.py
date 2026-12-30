"""The demo seed gives a reviewer something coherent to look at."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.demo import seed_demo
from sliphaven.errors import ConflictError
from sliphaven.spec.enums import ContractStatus
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.stays import StayRepository


@pytest.fixture
def seeded(connection: sqlite3.Connection, clock: FixedClock):
    summary = seed_demo(connection, clock, actor="ops")
    return connection, clock, summary


def contract_month(summary) -> date:
    return summary.billable_month.replace(day=1)


def test_seed_fills_an_empty_database(seeded):
    connection, clock, summary = seeded
    assert summary.marina == "Harbour Point"
    assert (summary.docks, summary.berths, summary.owners) == (2, 6, 3)
    assert (summary.vessels, summary.contracts, summary.stays) == (3, 1, 1)
    assert contract_month(summary) == date(2026, 6, 1)
    assert len(BerthRepository(connection, clock).list_all()) == 6


def test_seed_leaves_a_contract_running_and_a_vessel_in_the_water(seeded):
    connection, clock, _ = seeded
    contracts = ContractRepository(connection, clock).list_all()
    assert [row.status for row in contracts] == [ContractStatus.ACTIVE]
    stays = StayRepository(connection, clock).list_all()
    assert stays[0].period.start < clock.today() < stays[0].period.end
    assert stays[0].status.value == "checked_in"


def test_seed_refuses_a_database_that_already_holds_a_marina(seeded):
    connection, clock, _ = seeded
    with pytest.raises(ConflictError):
        seed_demo(connection, clock, actor="ops")
    assert len(OwnerRepository(connection, clock).list_all()) == 3


def test_seed_tariffs_cover_both_seasons(seeded):
    connection, clock, _ = seeded
    plans = RatePlanRepository(connection, clock).list_all()
    assert {plan.season.value for plan in plans} == {"summer", "winter"}
    assert all(plan.effective_from <= clock.today() for plan in plans)


def test_seed_works_from_a_midsummer_clock(connection: sqlite3.Connection):
    """A reviewer may run this in any month: the season start must not be ahead."""
    clock = FixedClock(datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc))
    summary = seed_demo(connection, clock, actor="ops")
    contract = ContractRepository(connection, clock).list_all()[0]
    assert contract.period.start == date(2026, 5, 1)
    assert summary.contracts == 1
