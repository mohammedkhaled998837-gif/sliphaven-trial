"""A boat that changed hands.

A marina hears it in the office: the boat was sold, and from now on the invoices go to somebody
else. The vessel record moves to the new owner, and its history - the contracts it ran, the invoices
it was billed - stays where it is, because moving those would rewrite who owed what.

One thing is refused. A boat with an agreement still running cannot change hands quietly: the berth
is contracted to the old owner and the next bill would go to somebody who never signed for it.
Close or transfer the contract first, and the vessel follows.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.spec.entities import Owner, Vessel
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.vessels import VesselRepository


@dataclass(frozen=True, slots=True)
class Transferred:
    """The boat as it now stands, and the owner it left and joined."""

    vessel: Vessel
    was: Owner
    now: Owner


def _running_agreements(connection: sqlite3.Connection, vessel_id: str) -> tuple[int, int]:
    """Contracts and stays on this boat that have not finished."""
    contracts = connection.execute(
        "SELECT count(*) FROM contracts WHERE vessel_id = ? AND status = 'active'", (vessel_id,)
    ).fetchone()
    stays = connection.execute(
        "SELECT count(*) FROM stays WHERE vessel_id = ? AND checked_out_on IS NULL", (vessel_id,)
    ).fetchone()
    return (
        int(contracts[0]) if contracts is not None else 0,
        int(stays[0]) if stays is not None else 0,
    )


def transfer_vessel(
    connection: sqlite3.Connection,
    clock: Clock,
    vessel_id: str,
    *,
    to_owner: str,
    on: date,
    actor: str,
    reason: str = "",
) -> Transferred:
    """Move one boat to another owner, leaving its billing history where it is."""
    if on > clock.today():
        raise ValidationError("a transfer cannot be dated after today", given=on.isoformat())
    with transaction(connection):
        vessels = VesselRepository(connection, clock)
        owners = OwnerRepository(connection, clock)
        vessel = vessels.get(vessel_id)
        target = owners.get(to_owner)
        if vessel.owner_id == target.id:
            raise ValidationError(
                "that boat already belongs to that owner", vessel=vessel.id, owner=target.id
            )
        contracts, stays = _running_agreements(connection, vessel.id)
        if contracts or stays:
            raise RuleViolation(
                "that boat still has an agreement running",
                vessel=vessel.id,
                contracts=contracts,
                stays=stays,
            )
        was = owners.get(vessel.owner_id)
        moved = vessels.reassign(vessel.id, owner_id=target.id, on=on, actor=actor, reason=reason)
    return Transferred(vessel=moved, was=was, now=target)
