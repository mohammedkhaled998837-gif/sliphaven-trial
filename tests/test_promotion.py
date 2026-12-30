"""Offering a freed berth to the waiting list."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.promotion import promote
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass, WaitlistStatus
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.waitlist import WaitlistRepository
from tests import factories

JUNE = DateRange(date(2026, 6, 1), date(2026, 7, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock) -> dict[str, object]:  # type: ignore[no-untyped-def]
    return factories.make_yard(connection, clock)


def _waiting(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],
    *,  # type: ignore[no-untyped-def]
    registration: str,
    priority: int = 0,
    min_length_mm: int = 0,
    loa_mm: int = 11000,
) -> str:
    owner = factories.make_owner(connection, clock, name=f"Owner {registration}")
    vessel = factories.make_vessel(
        connection,
        clock,
        owner,
        name=f"Boat {registration}",
        registration=registration,
        loa_mm=loa_mm,
    )
    entry = WaitlistRepository(connection, clock).add(
        vessel_id=vessel.id,
        owner_id=owner.id,
        berth_class=BerthClass.MEDIUM,
        min_length_mm=min_length_mm,
        requested_from=date(2026, 5, 1),
        priority=priority,
        actor="ops",
    )
    return entry.id


def _promote_here(
    connection: sqlite3.Connection,
    clock: object,
    yard: dict[str, object],
) -> object:
    """Offer the freed berth to the best entry waiting for one."""
    return promote(
        connection,
        clock,  # type: ignore[arg-type]
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        period=JUNE,
        policy=FitPolicy(),
        actor="ops",
    )


def test_the_best_priority_entry_gets_the_offer(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    low = _waiting(connection, clock, yard, registration="US-1")
    high = _waiting(connection, clock, yard, registration="US-2", priority=5)
    result = _promote_here(connection, clock, yard)
    assert result.is_offered
    assert result.offered is not None
    assert result.offered.id == high
    statuses = {
        entry.id: entry.status for entry in WaitlistRepository(connection, clock).list_waiting()
    }
    assert high not in statuses
    assert statuses[low] is WaitlistStatus.WAITING


def test_a_boat_that_does_not_fit_is_skipped_with_a_reason(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _waiting(connection, clock, yard, registration="US-3", priority=9, loa_mm=20000)
    small = _waiting(connection, clock, yard, registration="US-4")
    result = _promote_here(connection, clock, yard)
    assert result.offered is not None and result.offered.id == small
    assert result.candidates[0].eligible is False
    assert "too_long" in result.candidates[0].reason


def test_an_entry_asking_for_a_longer_berth_is_skipped(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _waiting(connection, clock, yard, registration="US-5", min_length_mm=15000)
    result = _promote_here(connection, clock, yard)
    assert not result.is_offered
    assert "shorter" in result.candidates[0].reason


def test_a_closed_berth_offers_nothing(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    _waiting(connection, clock, yard, registration="US-6")
    ClosureRepository(connection, clock).create(
        berth_id=yard["berth"].id,
        period=JUNE,
        reason="Dredging",
        actor="ops",  # type: ignore[attr-defined]
    )
    result = _promote_here(connection, clock, yard)
    assert not result.is_offered
    assert "not free" in result.candidates[0].reason


def test_a_dry_run_ranks_without_offering(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    entry = _waiting(connection, clock, yard, registration="US-7")
    result = promote(
        connection,
        clock,
        berth_id=yard["berth"].id,
        period=JUNE,  # type: ignore[attr-defined]
        policy=FitPolicy(),
        actor="ops",
        offer=False,
    )
    assert not result.is_offered
    assert WaitlistRepository(connection, clock).get(entry).status is WaitlistStatus.WAITING
