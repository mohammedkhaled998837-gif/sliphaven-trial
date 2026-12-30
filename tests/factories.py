"""Builders for the records most tests need, so setup is not copy-pasted.

Every builder goes through a repository, never a raw INSERT, so a test that
uses one also proves the creator still accepts the values it passes.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.clock import Clock
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import (
    Berth,
    Contract,
    Dock,
    Marina,
    Owner,
    RatePlan,
    Vessel,
    WorkOrder,
)
from sliphaven.spec.enums import (
    BerthClass,
    ChargeKind,
    ContractStatus,
    RateUnit,
    Season,
    VesselType,
)
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.vessels import VesselRepository

ACTOR = "ops"


def make_marina(connection: sqlite3.Connection, clock: Clock) -> Marina:
    return MarinaRepository(connection, clock).create(
        name="Harbour Point Marina", currency="USD", actor=ACTOR
    )


def make_dock(connection: sqlite3.Connection, clock: Clock, marina: Marina) -> Dock:
    return DockRepository(connection, clock).create(
        marina_id=marina.id, code="A", name="North walkway", actor=ACTOR
    )


def make_berth(
    connection: sqlite3.Connection,
    clock: Clock,
    dock: Dock,
    *,
    code: str = "A1",
    berth_class: BerthClass = BerthClass.MEDIUM,
    length_mm: int = 12000,
    beam_mm: int = 4200,
    depth_mm: int = 2500,
) -> Berth:
    return BerthRepository(connection, clock).create(
        dock_id=dock.id,
        code=code,
        berth_class=berth_class,
        length_mm=length_mm,
        beam_mm=beam_mm,
        depth_mm=depth_mm,
        power_amps=32,
        has_water=True,
        actor=ACTOR,
    )


def make_owner(connection: sqlite3.Connection, clock: Clock, name: str = "A. Fisher") -> Owner:
    return OwnerRepository(connection, clock).create(name=name, actor=ACTOR)


def make_vessel(
    connection: sqlite3.Connection,
    clock: Clock,
    owner: Owner,
    *,
    name: str = "Sea Otter",
    registration: str = "US-1234",
    loa_mm: int = 11500,
    beam_mm: int = 3600,
    draft_mm: int = 1800,
) -> Vessel:
    return VesselRepository(connection, clock).create(
        owner_id=owner.id,
        name=name,
        registration=registration,
        loa_mm=loa_mm,
        beam_mm=beam_mm,
        draft_mm=draft_mm,
        vessel_type=VesselType.SAIL,
        actor=ACTOR,
    )


def make_plan(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    code: str = "MED-SUMMER-NIGHT",
    berth_class: BerthClass = BerthClass.MEDIUM,
    season: Season = Season.SUMMER,
    unit: RateUnit = RateUnit.NIGHT,
    amount: str = "75.00",
    min_nights: int = 1,
    liveaboard: str = "10.00",
    water: str = "3.00",
    included_kwh_milli: int = 0,
    water_cents_per_m3: int = 0,
    tiers: list[tuple[int | None, int]] | None = None,
    effective_from: date = date(2026, 1, 1),
) -> RatePlan:
    return RatePlanRepository(connection, clock).create(
        code=code,
        berth_class=berth_class,
        season=season,
        unit=unit,
        amount=Money.parse(amount),
        effective_from=effective_from,
        min_nights=min_nights,
        liveaboard_per_night=Money.parse(liveaboard),
        water_per_night=Money.parse(water),
        power_included_kwh_milli=included_kwh_milli,
        water_cents_per_m3=water_cents_per_m3,
        tiers=tiers,
        actor=ACTOR,
    )


def make_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    owner: Owner,
    vessel: Vessel,
    berth: Berth,
    plan: RatePlan,
    period: DateRange | None = None,
    season: Season = Season.SUMMER,
    status: ContractStatus = ContractStatus.ACTIVE,
    deposit: Money | None = None,
) -> Contract:
    repository = ContractRepository(connection, clock)
    contract = repository.create(
        owner_id=owner.id,
        vessel_id=vessel.id,
        berth_id=berth.id,
        season=season,
        period=period or DateRange(date(2026, 5, 1), date(2026, 11, 1)),
        rate_plan_id=plan.id,
        deposit=deposit or Money.zero(),
        actor=ACTOR,
    )
    if status is not ContractStatus.DRAFT:
        contract = repository.set_status(contract.id, status, actor=ACTOR)
    return contract


def make_yard_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    yard: dict[str, object],
    **overrides: object,
) -> Contract:
    """A contract on the conftest marina, with any field overridden.

    Every repository test starts from the same marina and needs a contract on its
    berth with its owner, vessel and tariff. Spelling those four out each time is
    what made these files look alike; the override keeps the differences visible.
    """
    arguments: dict[str, object] = {
        "owner": yard["owner"],
        "vessel": yard["vessel"],
        "berth": yard["berth"],
        "plan": yard["plan"],
    }
    arguments.update(overrides)
    return make_contract(connection, clock, **arguments)  # type: ignore[arg-type]


def make_yard(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    berth_code: str = "A1",
    berth_class: BerthClass = BerthClass.MEDIUM,
    berth_length_mm: int = 12000,
    berth_beam_mm: int = 4200,
    loa_mm: int = 11500,
    beam_mm: int = 3600,
    plan_code: str = "MED-NIGHT",
    plan_unit: RateUnit = RateUnit.NIGHT,
    plan_amount: str = "75.00",
    min_nights: int = 1,
    owner_name: str = "A. Fisher",
    registration: str = "US-1234",
) -> dict[str, object]:
    """A marina with one dock, one berth, one owner, one vessel and one tariff.

    Nearly every domain test needs the same five records before it can say
    anything about berths, so the stack is built once here and the test only
    names the parts that differ.
    """
    marina = make_marina(connection, clock)
    dock = make_dock(connection, clock, marina)
    berth = make_berth(
        connection,
        clock,
        dock,
        code=berth_code,
        berth_class=berth_class,
        length_mm=berth_length_mm,
        beam_mm=berth_beam_mm,
    )
    owner = make_owner(connection, clock, owner_name)
    vessel = make_vessel(
        connection, clock, owner, registration=registration, loa_mm=loa_mm, beam_mm=beam_mm
    )
    plan = make_plan(
        connection,
        clock,
        code=plan_code,
        unit=plan_unit,
        amount=plan_amount,
        min_nights=min_nights,
    )
    return {
        "marina": marina,
        "dock": dock,
        "berth": berth,
        "owner": owner,
        "vessel": vessel,
        "plan": plan,
    }


def make_monthly_yard(
    connection: sqlite3.Connection, clock: Clock, **overrides: object
) -> dict[str, object]:
    """A yard whose tariff is the monthly one most contract tests bill against."""
    return make_yard(
        connection,
        clock,
        plan_code="MED-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
        **overrides,  # type: ignore[arg-type]
    )


def open_job(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    berth_id: str,
    summary: str = "Replace the outer piling",
    opened_on: date = date(2026, 9, 9),
    **overrides: object,
) -> WorkOrder:
    """A work order on a berth, for the tests that only need one to exist."""
    from sliphaven.domain.maintenance import open_work_order

    return open_work_order(
        connection,
        clock,
        summary=summary,
        opened_on=opened_on,
        actor=ACTOR,
        berth_id=berth_id,
        **overrides,  # type: ignore[arg-type]
    )


def charge_line(
    description: str = "Berth A1, one month",
    amount: Money | None = None,
    quantity_milli: int = 1000,
) -> ChargeLine:
    """One invoice line, for the tests that only need a document to exist."""
    return ChargeLine(
        kind=ChargeKind.BERTH,
        description=description,
        quantity_milli=quantity_milli,
        unit_amount=amount or Money(124_000),
    )
