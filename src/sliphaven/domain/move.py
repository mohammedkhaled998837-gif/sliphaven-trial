"""Moving a boat to another berth.

A move is a placement like any other: the new berth has to fit the vessel and be
free for the whole window, and the berth being left must not be counted as a
conflict with itself.
"""

from __future__ import annotations

import sqlite3

from sliphaven.clock import Clock
from sliphaven.domain.availability import conflicts_with, days_ahead, with_notes
from sliphaven.domain.fit import FitPolicy, evaluate_fit
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.spec.entities import Contract, Stay
from sliphaven.spec.enums import ContractStatus, StayStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.vessels import VesselRepository


def move_stay(
    connection: sqlite3.Connection,
    clock: Clock,
    stay_id: str,
    berth_id: str,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
    actor: str,
) -> Stay:
    with transaction(connection):
        stays = StayRepository(connection, clock)
        stay = stays.get(stay_id)
        if stay.status is StayStatus.CHECKED_OUT:
            raise RuleViolation("a stay that has left cannot be moved", stay=stay_id)
        if stay.status is StayStatus.CANCELLED:
            raise RuleViolation("a cancelled stay cannot be moved", stay=stay_id)
        _require_usable(
            connection, clock, stay.vessel_id, berth_id, stay, policy, tide_mm, own_kind="stay"
        )
        return stays.set_berth(stay_id, berth_id, actor=actor)


def move_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    berth_id: str,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
    actor: str,
) -> Contract:
    with transaction(connection):
        contracts = ContractRepository(connection, clock)
        contract = contracts.get(contract_id)
        if contract.status is ContractStatus.TERMINATED:
            raise RuleViolation("a terminated contract cannot be moved", contract=contract_id)
        _require_usable(
            connection,
            clock,
            contract.vessel_id,
            berth_id,
            contract,
            policy,
            tide_mm,
            own_kind="contract",
        )
        return contracts.set_berth(contract_id, berth_id, actor=actor)


def _require_usable(
    connection: sqlite3.Connection,
    clock: Clock,
    vessel_id: str,
    berth_id: str,
    claim: Contract | Stay,
    policy: FitPolicy,
    tide_mm: int,
    *,
    own_kind: str,
) -> None:
    vessel = VesselRepository(connection, clock).get(vessel_id)
    berth = BerthRepository(connection, clock).get(berth_id)
    if berth.id == claim.berth_id:
        raise ValidationError("that boat is already on that berth", berth=berth.code)
    fit = evaluate_fit(vessel, berth, policy, tide_mm=tide_mm)
    if not fit.fits:
        raise RuleViolation(
            "the vessel does not fit the berth it would move to",
            berth=berth.code,
            findings=[finding.code for finding in fit.findings],
        )
    ahead = days_ahead(claim.period, clock.today())
    windows = [
        window
        for window in OccupancyRepository(connection, clock).windows(ahead)
        if not (window.kind == own_kind and window.ref_id == claim.id)
    ]
    conflicts = conflicts_with(berth, ahead, windows)
    if conflicts:
        raise RuleViolation(
            with_notes("the berth it would move to is taken for part of the period", conflicts),
            berth=berth.code,
            conflicts=[str(window.period) for window in conflicts],
        )
