"""Placing a boat on a berth: fit, availability and state together.

Activation and check-in are the two moments where the marina commits a berth.
Both re-read the occupancy inside the write transaction, so two operators
clicking at the same second cannot both take the last berth.
"""

from __future__ import annotations

import sqlite3

from sliphaven.clock import Clock
from sliphaven.domain.availability import conflicts_with, with_notes
from sliphaven.domain.fit import FitPolicy, evaluate_fit
from sliphaven.domain.lifecycle import (
    CONTRACT_TRANSITIONS,
    STAY_TRANSITIONS,
    require_transition,
)
from sliphaven.errors import RuleViolation
from sliphaven.spec.entities import Contract, Stay
from sliphaven.spec.enums import ContractStatus, StayStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.vessels import VesselRepository


def activate_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
    actor: str,
) -> Contract:
    """Move a draft contract to active once the berth is proven usable."""
    with transaction(connection):
        contracts = ContractRepository(connection, clock)
        contract = contracts.get(contract_id)
        require_transition(
            contract.status, ContractStatus.ACTIVE, CONTRACT_TRANSITIONS, subject="contract"
        )
        _require_free(connection, clock, contract, policy, tide_mm, own_kind="contract")
        return contracts.set_status(contract_id, ContractStatus.ACTIVE, actor=actor)


def check_in_stay(
    connection: sqlite3.Connection,
    clock: Clock,
    stay_id: str,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
    actor: str,
) -> Stay:
    """Check a planned stay in once the berth is free and the boat fits."""
    with transaction(connection):
        stays = StayRepository(connection, clock)
        stay = stays.get(stay_id)
        require_transition(stay.status, StayStatus.CHECKED_IN, STAY_TRANSITIONS, subject="stay")
        _require_free(connection, clock, stay, policy, tide_mm, own_kind="stay")
        return stays.set_status(stay_id, StayStatus.CHECKED_IN, actor=actor)


def _require_free(
    connection: sqlite3.Connection,
    clock: Clock,
    claim: Contract | Stay,
    policy: FitPolicy,
    tide_mm: int,
    *,
    own_kind: str,
) -> None:
    vessel = VesselRepository(connection, clock).get(claim.vessel_id)
    berth = BerthRepository(connection, clock).get(claim.berth_id)
    fit = evaluate_fit(vessel, berth, policy, tide_mm=tide_mm)
    if not fit.fits:
        raise RuleViolation(
            "the vessel does not fit that berth",
            berth=berth.code,
            findings=[finding.code for finding in fit.findings],
            detail=[finding.detail for finding in fit.findings],
        )
    windows = [
        window
        for window in OccupancyRepository(connection, clock).windows(
            claim.period, due_today=own_kind == "stay"
        )
        if not (window.kind == own_kind and window.ref_id == claim.id)
    ]
    conflicts = conflicts_with(berth, claim.period, windows)
    if conflicts:
        raise RuleViolation(
            with_notes("that berth is already taken for part of the period", conflicts),
            berth=berth.code,
            conflicts=[
                {"kind": window.kind, "period": str(window.period), "status": window.status}
                for window in conflicts
            ],
        )
