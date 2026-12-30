"""A small marina to try the tool against.

A reviewer should be able to run one command and have something to look at: two
docks, a handful of berths, owners with vessels, tariffs for both seasons, a
seasonal contract and a transient stay. The seed refuses to run twice, so it can
never quietly mix with real records.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.domain.deposits import take_deposit
from sliphaven.errors import ConflictError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Owner, RatePlan, Vessel
from sliphaven.spec.enums import (
    BerthClass,
    ContractStatus,
    RateUnit,
    Season,
    StayStatus,
    VesselType,
)
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.vessels import VesselRepository

BERTH_PLAN = (
    ("A1", BerthClass.SMALL, 9000, 3500, 2200, 16),
    ("A2", BerthClass.MEDIUM, 12000, 4200, 2500, 32),
    ("A3", BerthClass.MEDIUM, 12000, 4200, 2500, 32),
    ("A4", BerthClass.LARGE, 16000, 5200, 3200, 63),
    ("B1", BerthClass.LARGE, 16000, 5200, 3200, 63),
    ("B2", BerthClass.SUPERYACHT, 24000, 6500, 4000, 125),
)

OWNERS = (
    ("A. Fisher", "Sea Otter", "US-1234", 11500, 3600, 1800, VesselType.SAIL),
    ("B. Okonkwo", "Nightjar", "GB-7781", 15800, 4800, 2600, VesselType.MOTOR),
    ("C. Salas", "Two Cats", "ES-4410", 12200, 6600, 1200, VesselType.CATAMARAN),
)


@dataclass(frozen=True, slots=True)
class DemoSummary:
    marina: str
    docks: int
    berths: int
    owners: int
    vessels: int
    contracts: int
    stays: int
    #: A month inside the seeded contract, so a first invoice run has something to bill.
    billable_month: date


def seed_demo(connection: sqlite3.Connection, clock: Clock, *, actor: str) -> DemoSummary:
    """Create a small, coherent marina; refuse if one already exists."""
    marinas = MarinaRepository(connection, clock)
    if marinas.find_first() is not None:
        raise ConflictError(
            "this database already holds a marina; the demo seed only fills an empty one"
        )
    today = clock.today()
    season_start = date(today.year, 5, 1) if today.month >= 5 else date(today.year - 1, 5, 1)
    with transaction(connection):
        marina = marinas.create(name="Harbour Point", currency="USD", actor=actor)
        docks = [
            DockRepository(connection, clock).create(
                marina_id=marina.id, code=code, name=name, actor=actor
            )
            for code, name in (("A", "North walkway"), ("B", "South walkway"))
        ]
        berths = []
        for index, (code, berth_class, length, beam, depth, amps) in enumerate(BERTH_PLAN):
            berths.append(
                BerthRepository(connection, clock).create(
                    dock_id=docks[0].id if index < 4 else docks[1].id,
                    code=code,
                    berth_class=berth_class,
                    length_mm=length,
                    beam_mm=beam,
                    depth_mm=depth,
                    power_amps=amps,
                    has_water=True,
                    actor=actor,
                )
            )
        plans = _plans(connection, clock, actor, season_start)
        owners, vessels = _fleet(connection, clock, actor)
        contract = ContractRepository(connection, clock).create(
            owner_id=owners[0].id,
            vessel_id=vessels[0].id,
            berth_id=berths[1].id,
            season=Season.SUMMER,
            period=DateRange(season_start, season_start + timedelta(days=184)),
            rate_plan_id=plans["summer_month"].id,
            deposit=Money.parse("250.00"),
            actor=actor,
        )
        ContractRepository(connection, clock).set_status(
            contract.id, ContractStatus.ACTIVE, actor=actor
        )
        take_deposit(
            connection,
            clock,
            contract.id,
            Money.parse("250.00"),
            moved_on=season_start,
            actor=actor,
        )
        stays = StayRepository(connection, clock)
        stay = stays.create(
            owner_id=owners[2].id,
            vessel_id=vessels[2].id,
            berth_id=berths[5].id,
            period=DateRange(today - timedelta(days=2), today + timedelta(days=3)),
            rate_plan_id=plans["summer_night"].id,
            liveaboard=False,
            actor=actor,
        )
        stays.set_status(stay.id, StayStatus.CHECKED_IN, actor=actor)
    return DemoSummary(
        marina=marina.name,
        docks=len(docks),
        berths=len(berths),
        owners=len(owners),
        vessels=len(vessels),
        contracts=1,
        stays=1,
        billable_month=season_start + timedelta(days=32),
    )


def _plans(
    connection: sqlite3.Connection, clock: Clock, actor: str, effective: date
) -> dict[str, RatePlan]:
    repository = RatePlanRepository(connection, clock)
    return {
        "summer_month": repository.create(
            code="DEMO-SUMMER-MONTH",
            berth_class=BerthClass.MEDIUM,
            season=Season.SUMMER,
            unit=RateUnit.MONTH,
            amount=Money.parse("1240.00"),
            effective_from=effective,
            tiers=[(100_000, 25), (None, 30)],
            actor=actor,
        ),
        "winter_month": repository.create(
            code="DEMO-WINTER-MONTH",
            berth_class=BerthClass.MEDIUM,
            season=Season.WINTER,
            unit=RateUnit.MONTH,
            amount=Money.parse("900.00"),
            effective_from=effective,
            tiers=[(100_000, 25), (None, 30)],
            actor=actor,
        ),
        "summer_night": repository.create(
            code="DEMO-SUMMER-NIGHT",
            berth_class=BerthClass.SUPERYACHT,
            season=Season.SUMMER,
            unit=RateUnit.NIGHT,
            amount=Money.parse("180.00"),
            effective_from=effective,
            min_nights=2,
            liveaboard_per_night=Money.parse("25.00"),
            water_per_night=Money.parse("6.00"),
            tiers=[(None, 35)],
            actor=actor,
        ),
    }


def _fleet(
    connection: sqlite3.Connection, clock: Clock, actor: str
) -> tuple[list[Owner], list[Vessel]]:
    owners: list[Owner] = []
    vessels: list[Vessel] = []
    for name, vessel_name, registration, loa, beam, draft, kind in OWNERS:
        owner = OwnerRepository(connection, clock).create(
            name=name, email=f"{name.split()[0].lower()}@example.invalid", actor=actor
        )
        owners.append(owner)
        vessels.append(
            VesselRepository(connection, clock).create(
                owner_id=owner.id,
                name=vessel_name,
                registration=registration,
                loa_mm=loa,
                beam_mm=beam,
                draft_mm=draft,
                vessel_type=kind,
                actor=actor,
            )
        )
    return owners, vessels
