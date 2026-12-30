"""Contracts, stays, closures, the waiting list and the occupancy read model."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.enums import (
    BerthClass,
    ContractStatus,
    StayStatus,
    WaitlistStatus,
)
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.waitlist import WaitlistRepository
from tests import factories
from tests.scenarios import open_stay

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


def test_contract_status_moves_and_is_recorded(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = factories.make_yard_contract(connection, clock, yard, status=ContractStatus.DRAFT)
    assert contract.status is ContractStatus.DRAFT
    repository = ContractRepository(connection, clock)
    active = repository.set_status(contract.id, ContractStatus.ACTIVE, actor="ops")
    assert active.status is ContractStatus.ACTIVE
    assert repository.set_status(contract.id, ContractStatus.ACTIVE, actor="ops") == active
    assert repository.list_all(status=ContractStatus.ACTIVE) == [active]
    assert repository.list_all(berth_id=contract.berth_id) == [active]
    assert repository.list_by_ids([contract.id]) == [active]
    extended = repository.extend(contract.id, date(2026, 11, 15), actor="ops")
    assert extended.period.end == date(2026, 11, 15)
    assert repository.extend(contract.id, date(2026, 11, 15), actor="ops") == extended
    with pytest.raises(ValidationError):
        repository.extend(contract.id, date(2026, 5, 1), actor="ops")
    with pytest.raises(NotFoundError):
        repository.get("ctr_missing")


def _stay_in(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
    *,
    period: DateRange,
    liveaboard: bool = False,
    actor: str = "ops",
):
    """A stay for the fixture's owner, vessel, berth and tariff."""
    return open_stay(connection, clock, yard, period=period, liveaboard=liveaboard)


def _contract_args(yard: dict[str, object], **overrides: object) -> dict[str, object]:  # type: ignore[no-untyped-def]
    """The arguments a contract on the fixture marina takes."""
    arguments: dict[str, object] = {
        "owner_id": yard["owner"].id,  # type: ignore[attr-defined]
        "vessel_id": yard["vessel"].id,  # type: ignore[attr-defined]
        "berth_id": yard["berth"].id,  # type: ignore[attr-defined]
        "season": yard["plan"].season,  # type: ignore[attr-defined]
        "period": DateRange(date(2026, 5, 1), date(2026, 11, 1)),
        "rate_plan_id": yard["plan"].id,  # type: ignore[attr-defined]
        "deposit": factories.Money.zero(),
        "actor": "ops",
    }
    arguments.update(overrides)
    return arguments


def test_contract_validation(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    repository = ContractRepository(connection, clock)
    with pytest.raises(ValidationError):
        repository.create(
            **_contract_args(yard, period=DateRange(date(2026, 5, 1), date(2026, 5, 1)))
        )


def test_stay_lifecycle_and_departure_change(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    repository = StayRepository(connection, clock)
    stay = _stay_in(
        connection,
        clock,
        yard,
        period=DateRange(date(2026, 5, 1), date(2026, 5, 4)),
        liveaboard=True,
    )
    assert stay.status is StayStatus.PLANNED
    assert repository.list_all(status=StayStatus.PLANNED) == [stay]
    checked_in = repository.set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    assert checked_in.status is StayStatus.CHECKED_IN
    longer = repository.set_departure(stay.id, date(2026, 5, 6), actor="ops")
    assert longer.period.nights == 5
    assert repository.set_departure(stay.id, date(2026, 5, 6), actor="ops") == longer
    with pytest.raises(ValidationError):
        repository.set_departure(stay.id, date(2026, 5, 1), actor="ops")
    with pytest.raises(ValidationError):
        repository.create(
            owner_id=stay.owner_id,
            vessel_id=stay.vessel_id,
            berth_id=stay.berth_id,
            period=DateRange(date(2026, 5, 1), date(2026, 5, 1)),
            rate_plan_id=stay.rate_plan_id,
            liveaboard=False,
            actor="ops",
        )


def test_closures_need_exactly_one_scope(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    repository = ClosureRepository(connection, clock)
    berth_closure = repository.create(
        berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        period=DateRange(date(2026, 5, 10), date(2026, 5, 12)),
        reason="Pile inspection",
        actor="ops",
    )
    dock_closure = repository.create(
        dock_id=yard["dock"].id,  # type: ignore[attr-defined]
        period=DateRange(date(2026, 6, 1), date(2026, 6, 3)),
        reason="Dredging",
        actor="ops",
    )
    assert {closure.id for closure in repository.list_all()} == {berth_closure.id, dock_closure.id}
    with pytest.raises(ValidationError):
        repository.create(
            period=DateRange(date(2026, 5, 1), date(2026, 5, 2)),
            reason="Both",
            actor="ops",
            berth_id=yard["berth"].id,
            dock_id=yard["dock"].id,  # type: ignore[attr-defined]
        )
    with pytest.raises(ValidationError):
        repository.create(
            period=DateRange(date(2026, 5, 1), date(2026, 5, 2)),
            reason="  ",
            actor="ops",
            berth_id=yard["berth"].id,  # type: ignore[attr-defined]
        )
    repository.remove(dock_closure.id, actor="ops")
    assert [closure.id for closure in repository.list_all()] == [berth_closure.id]
    with pytest.raises(NotFoundError):
        repository.get(dock_closure.id)


def _waiting(repository: WaitlistRepository, yard: dict[str, object], **overrides: object):  # type: ignore[no-untyped-def]
    """A waiting entry for the fixture's owner and vessel."""
    fields: dict[str, object] = {
        "vessel_id": yard["vessel"].id,  # type: ignore[attr-defined]
        "owner_id": yard["owner"].id,  # type: ignore[attr-defined]
        "berth_class": BerthClass.MEDIUM,
        "min_length_mm": 11000,
        "requested_from": date(2026, 4, 1),
        "priority": 0,
        "actor": "ops",
    }
    fields.update(overrides)
    return repository.add(**fields)  # type: ignore[arg-type]


def test_waitlist_orders_by_priority_then_waiting_since(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    repository = WaitlistRepository(connection, clock)
    late = _waiting(repository, yard)
    urgent = _waiting(repository, yard, requested_from=date(2026, 5, 1), priority=5)
    assert [entry.id for entry in repository.list_waiting()] == [urgent.id, late.id]
    assert repository.list_waiting(BerthClass.LARGE) == []
    placed = repository.set_status(urgent.id, WaitlistStatus.PLACED, actor="ops")
    assert placed.status is WaitlistStatus.PLACED
    assert [entry.id for entry in repository.list_waiting()] == [late.id]
    with pytest.raises(ValidationError):
        _waiting(repository, yard, min_length_mm=-1)


def _reading(repository: MeterRepository, contract, **overrides: object):  # type: ignore[no-untyped-def]
    """A meter reading on the contract's berth, overriding only what the test varies."""
    fields: dict[str, object] = {
        "read_on": date(2026, 5, 31),
        "kwh_milli": 125_500,
        "contract_id": contract.id,
        "actor": "ops",
    }
    fields.update(overrides)
    return repository.record(berth_id=contract.berth_id, **fields)  # type: ignore[arg-type]


def test_meter_readings_are_unique_per_day_and_agreement(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = factories.make_yard_contract(connection, clock, yard)
    repository = MeterRepository(connection, clock)
    reading = _reading(repository, contract)
    assert repository.list_for_contract(contract.id) == [reading]
    assert repository.totals_for_period(subject_kind="contract", period=MAY) == {
        contract.id: 125_500
    }
    with pytest.raises(ConflictError):
        _reading(repository, contract, kwh_milli=1)
    with pytest.raises(ValidationError):
        _reading(repository, contract, read_on=date(2026, 5, 30), kwh_milli=1, contract_id=None)
    with pytest.raises(ValidationError):
        _reading(repository, contract, read_on=date(2026, 5, 30), kwh_milli=-5)
    with pytest.raises(ValidationError):
        repository.totals_for_period(subject_kind="berth", period=MAY)


def test_occupancy_windows_gather_every_source(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    contract = factories.make_yard_contract(connection, clock, yard)
    stay = StayRepository(connection, clock).create(
        owner_id=contract.owner_id,
        vessel_id=contract.vessel_id,
        berth_id=contract.berth_id,
        period=DateRange(date(2026, 5, 20), date(2026, 5, 22)),
        rate_plan_id=contract.rate_plan_id,
        liveaboard=False,
        actor="ops",
    )
    ClosureRepository(connection, clock).create(
        dock_id=yard["dock"].id,  # type: ignore[attr-defined]
        period=DateRange(date(2026, 5, 25), date(2026, 5, 26)),
        reason="Dredging",
        actor="ops",
    )
    windows = OccupancyRepository(connection, clock).windows(MAY)
    assert [window.kind for window in windows] == ["closure", "contract", "stay"]
    assert all(window.is_blocking for window in windows)
    assert windows[0].dock_id == yard["dock"].id  # type: ignore[attr-defined]
    later = OccupancyRepository(connection, clock).windows(
        DateRange(date(2026, 8, 1), date(2026, 9, 1))
    )
    assert [window.kind for window in later] == ["contract"]
    assert later[0].period.end == date(2026, 11, 1)
    assert stay.id
