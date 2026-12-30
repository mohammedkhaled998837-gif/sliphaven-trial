"""The inventory repositories: uniqueness, validation and audit on every write."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.money import Money
from sliphaven.spec.enums import BerthClass, BerthStatus, RateUnit, Season, VesselType
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.common import escape_like
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.vessels import VesselRepository


@pytest.fixture()
def marina(connection: sqlite3.Connection, clock) -> str:  # type: ignore[no-untyped-def]
    return (
        MarinaRepository(connection, clock)
        .create(name="Harbour Point", currency="usd", actor="ops")
        .id
    )


def test_only_one_marina_per_database(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    repository = MarinaRepository(connection, clock)
    first = repository.create(name="Harbour Point", currency="USD", actor="ops")
    assert repository.require_first() == first
    with pytest.raises(ConflictError):
        repository.create(name="Second Marina", currency="USD", actor="ops")


def test_marina_currency_and_name_are_validated(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    repository = MarinaRepository(connection, clock)
    with pytest.raises(ValidationError):
        repository.create(name="  ", currency="USD", actor="ops")
    with pytest.raises(ValidationError):
        repository.create(name="Port", currency="US", actor="ops")


def test_missing_marina_is_reported_not_defaulted(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(NotFoundError):
        MarinaRepository(connection, clock).require_first()


def test_dock_codes_are_unique_within_the_marina(
    connection: sqlite3.Connection,
    clock,
    marina: str,  # type: ignore[no-untyped-def]
) -> None:
    repository = DockRepository(connection, clock)
    dock = repository.create(marina_id=marina, code="A", name="North walkway", actor="ops")
    assert repository.get(dock.id) == dock
    assert [d.code for d in repository.list_all()] == ["A"]
    with pytest.raises(ConflictError):
        repository.create(marina_id=marina, code="A", name="Duplicate", actor="ops")
    with pytest.raises(NotFoundError):
        repository.get("dck_missing")


def _berth(repository: BerthRepository, dock, **overrides: object):  # type: ignore[no-untyped-def]
    """Create a berth on the fixture's dock, overriding only what the test is about."""
    fields: dict[str, object] = {
        "code": "A1",
        "berth_class": BerthClass.MEDIUM,
        "length_mm": 12000,
        "beam_mm": 4200,
        "depth_mm": 2500,
        "power_amps": 32,
        "has_water": True,
        "actor": "ops",
    }
    fields.update(overrides)
    return repository.create(dock_id=dock.id, **fields)  # type: ignore[arg-type]


def test_berths_are_validated_and_audited(
    connection: sqlite3.Connection,
    clock,
    marina: str,  # type: ignore[no-untyped-def]
) -> None:
    dock = DockRepository(connection, clock).create(
        marina_id=marina, code="A", name="North walkway", actor="ops"
    )
    repository = BerthRepository(connection, clock)
    berth = _berth(repository, dock)
    assert berth.status is BerthStatus.IN_SERVICE
    assert repository.get(berth.id) == berth
    assert repository.find_by_code(dock.id, "A1") == berth
    assert repository.find_by_code(dock.id, "A2") is None
    assert repository.list_by_ids([berth.id]) == [berth]
    assert repository.list_by_ids([]) == []
    with pytest.raises(ConflictError):
        _berth(repository, dock)
    with pytest.raises(ValidationError):
        _berth(repository, dock, code="A2", length_mm=0)
    with pytest.raises(ValidationError):
        _berth(repository, dock, code="A3", actor="  ")
    actions = [
        row["action"]
        for row in connection.execute("SELECT action FROM audit_events ORDER BY rowid")
    ]
    assert actions == ["marina.create", "dock.create", "berth.create"]
    assert connection.execute("SELECT count(*) FROM berths").fetchone()[0] == 1


def test_berth_status_change_is_recorded(
    connection: sqlite3.Connection,
    clock,
    marina: str,  # type: ignore[no-untyped-def]
) -> None:
    dock = DockRepository(connection, clock).create(
        marina_id=marina, code="A", name="North", actor="ops"
    )
    repository = BerthRepository(connection, clock)
    berth = _berth(
        repository,
        dock,
        berth_class=BerthClass.SMALL,
        length_mm=8000,
        beam_mm=3000,
        depth_mm=2000,
        power_amps=16,
        has_water=False,
    )
    updated = repository.set_status(berth.id, BerthStatus.OUT_OF_SERVICE, actor="ops")
    assert updated.status is BerthStatus.OUT_OF_SERVICE
    assert repository.set_status(berth.id, BerthStatus.OUT_OF_SERVICE, actor="ops") == updated
    assert repository.list_all(status=BerthStatus.OUT_OF_SERVICE) == [updated]
    assert repository.list_all(berth_class=BerthClass.SMALL, dock_id=dock.id) == [updated]
    detail = connection.execute(
        "SELECT detail FROM audit_events WHERE action = 'berth.status'"
    ).fetchone()["detail"]
    assert "out_of_service" in detail


def _vessel(repository: VesselRepository, owner, **overrides: object):  # type: ignore[no-untyped-def]
    """Create a vessel for the fixture's owner, overriding only what matters here."""
    fields: dict[str, object] = {
        "name": "Sea Otter",
        "registration": "us-1234",
        "loa_mm": 11500,
        "beam_mm": 3600,
        "draft_mm": 1800,
        "vessel_type": VesselType.SAIL,
        "actor": "ops",
    }
    fields.update(overrides)
    return repository.create(owner_id=owner.id, **fields)  # type: ignore[arg-type]


def test_vessel_registration_is_unique_and_dimensions_are_sane(
    connection: sqlite3.Connection,
    clock,  # type: ignore[no-untyped-def]
) -> None:
    owner = OwnerRepository(connection, clock).create(name="A. Fisher", actor="ops")
    repository = VesselRepository(connection, clock)
    vessel = _vessel(repository, owner)
    assert vessel.registration == "US-1234"
    assert repository.find_by_registration("us-1234") == vessel
    assert repository.list_all(owner_id=owner.id) == [vessel]
    assert repository.list_all(search="otter") == [vessel]
    assert repository.list_all(search="%") == []
    with pytest.raises(ConflictError):
        _vessel(repository, owner, name="Copy", registration="US-1234")
    with pytest.raises(ValidationError):
        _vessel(repository, owner, name="Wide", registration="US-9", loa_mm=9000, beam_mm=9000)
    with pytest.raises(ValidationError):
        repository.update_dimensions(vessel.id, loa_mm=0, beam_mm=1, draft_mm=1, actor="ops")
    updated = repository.update_dimensions(
        vessel.id, loa_mm=12000, beam_mm=3600, draft_mm=1900, actor="ops"
    )
    assert updated.loa_mm == 12000


def test_owner_contact_can_be_corrected(connection: sqlite3.Connection, clock) -> None:  # type: ignore[no-untyped-def]
    repository = OwnerRepository(connection, clock)
    owner = repository.create(name="B. Owner", email=" old@example.invalid ", actor="ops")
    assert owner.email == "old@example.invalid"
    updated = repository.update_contact(
        owner.id, email="new@example.invalid", phone="  ", billing_address=None, actor="ops"
    )
    assert updated.email == "new@example.invalid"
    assert updated.phone is None
    assert repository.list_by_ids([owner.id]) == [updated]
    with pytest.raises(NotFoundError):
        repository.get("own_missing")


def test_rate_plans_resolve_to_the_newest_started_plan(
    connection: sqlite3.Connection,
    clock,  # type: ignore[no-untyped-def]
) -> None:
    repository = RatePlanRepository(connection, clock)
    old = repository.create(
        code="med-summer-night-2025",
        berth_class=BerthClass.MEDIUM,
        season=Season.SUMMER,
        unit=RateUnit.NIGHT,
        amount=Money.parse("60.00"),
        effective_from=date(2025, 1, 1),
        actor="ops",
    )
    new = repository.create(
        code="med-summer-night-2026",
        berth_class=BerthClass.MEDIUM,
        season=Season.SUMMER,
        unit=RateUnit.NIGHT,
        amount=Money.parse("75.00"),
        effective_from=date(2026, 1, 1),
        liveaboard_per_night=Money.parse("10.00"),
        tiers=[(100_000, 25), (None, 40)],
        actor="ops",
    )
    assert (
        repository.resolve(
            berth_class=BerthClass.MEDIUM,
            season=Season.SUMMER,
            unit=RateUnit.NIGHT,
            on=date(2026, 5, 1),
        )
        == new
    )
    assert (
        repository.resolve(
            berth_class=BerthClass.MEDIUM,
            season=Season.SUMMER,
            unit=RateUnit.NIGHT,
            on=date(2024, 5, 1),
        )
        is None
    )
    assert repository.get(old.id) == old
    assert repository.find_by_code("MED-SUMMER-NIGHT-2026") == new
    tiers = repository.tiers_for(new.id)
    assert [(tier.ordinal, tier.up_to_kwh_milli, tier.cents_per_kwh) for tier in tiers] == [
        (1, 100_000, 25),
        (2, None, 40),
    ]
    with pytest.raises(ConflictError):
        repository.create(
            code="MED-SUMMER-NIGHT-2026",
            berth_class=BerthClass.MEDIUM,
            season=Season.SUMMER,
            unit=RateUnit.NIGHT,
            amount=Money.zero(),
            effective_from=date(2026, 1, 1),
            actor="ops",
        )
    with pytest.raises(ValidationError):
        repository.create(
            code="BAD",
            berth_class=BerthClass.MEDIUM,
            season=Season.SUMMER,
            unit=RateUnit.NIGHT,
            amount=Money.parse("-1.00"),
            effective_from=date(2026, 1, 1),
            actor="ops",
        )


def test_like_wildcards_are_escaped() -> None:
    assert escape_like("100%") == "100\\%"
    assert escape_like("a_b") == "a\\_b"
    assert escape_like("plain") == "plain"
