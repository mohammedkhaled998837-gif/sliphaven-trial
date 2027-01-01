"""What is on the water right now, for the screens that have to say so.

A contract is running when it is active or suspended and today falls inside its
season. A boat is afloat when its stay is checked in and today falls inside the
booking. Both questions are asked by more than one screen, so they are answered
once here.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Contract, Stay
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.stays import StayRepository


def running_contracts(
    connection: sqlite3.Connection,
    clock: Clock,
    today: date,
    *,
    berth_id: str | None = None,
    vessel_id: str | None = None,
) -> list[Contract]:
    """Contracts in force today, optionally for one berth or one boat."""
    return [
        contract
        for contract in ContractRepository(connection, clock).for_billing(
            DateRange(today, today + timedelta(days=1))
        )
        if (berth_id is None or contract.berth_id == berth_id)
        and (vessel_id is None or contract.vessel_id == vessel_id)
    ]


def afloat_stays(
    connection: sqlite3.Connection,
    clock: Clock,
    today: date,
    *,
    berth_id: str | None = None,
    vessel_id: str | None = None,
) -> list[Stay]:
    """Stays checked in today, optionally for one berth or one boat."""
    rows = connection.execute(
        "SELECT id FROM occupied_stays WHERE status<>'planned' AND arrival_date<=? "
        "AND service_end>? AND (? IS NULL OR berth_id=?) AND (? IS NULL OR vessel_id=?)",
        (today.isoformat(), today.isoformat(), berth_id, berth_id, vessel_id, vessel_id),
    )
    return StayRepository(connection, clock).list_by_ids([row["id"] for row in rows])
