"""One boat on one screen.

The dock needs the measurements that decide which berths fit, the owner it
belongs to, the contract or stay it is on, and how it has moved between berths.
Everything is read from the records that own it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reports.current import afloat_stays, running_contracts
from sliphaven.spec.entities import Contract, Owner, Stay, Vessel
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.vessels import VesselRepository


@dataclass(frozen=True, slots=True)
class VesselView:
    vessel: Vessel
    owner: Owner
    contract: Contract | None
    stay: Stay | None
    recent_stays: tuple[Stay, ...]


def build_vessel_view(
    connection: sqlite3.Connection, clock: Clock, vessel_id: str, today: date
) -> VesselView:
    """A boat, its owner, what it is on now and where it has been."""
    vessel = VesselRepository(connection, clock).get(vessel_id)
    owner = OwnerRepository(connection, clock).get(vessel.owner_id)
    running = running_contracts(connection, clock, today, vessel_id=vessel_id)
    afloat = afloat_stays(connection, clock, today, vessel_id=vessel_id)
    history = sorted(
        (stay for stay in StayRepository(connection, clock).list_all(vessel_id=vessel_id)),
        key=lambda stay: stay.period.start,
        reverse=True,
    )
    return VesselView(
        vessel=vessel,
        owner=owner,
        contract=running[0] if running else None,
        stay=afloat[0] if afloat else None,
        recent_stays=tuple(history[:5]),
    )
