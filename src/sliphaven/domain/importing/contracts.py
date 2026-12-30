"""Importing a season's contracts from the sheet the office already keeps.

A marina coming onto Sliphaven has the season written down somewhere: owner, boat, berth, tariff,
from and to. Reading it row by row is the difference between a migration that takes an afternoon and
one that takes a fortnight of retyping. Every row is resolved against what is already on file rather
than creating owners and boats as it goes, so a typo is a named row rather than a second account.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import InvalidOperation
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import parse_day, read_rows
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.errors import SliphavenError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Owner, Vessel
from sliphaven.spec.enums import ContractStatus, Season
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.vessels import VesselRepository

COLUMNS = ("owner", "registration", "dock", "berth", "plan", "start", "end")


def _season(start: object) -> Season:
    """Which season a contract starting in a given month belongs to."""
    month = getattr(start, "month", 1)
    return Season.SUMMER if 4 <= month <= 10 else Season.WINTER


def _deposit(values: dict[str, str]) -> tuple[Money, str | None]:
    """The deposit column, which is optional and read as a plain amount."""
    raw = values.get("deposit", "").strip()
    if not raw:
        return Money.zero(), None
    try:
        amount = Money.parse(raw)
    except (InvalidOperation, ValueError):
        return Money.zero(), f"deposit is not an amount: {raw}"
    if amount.is_negative:
        return Money.zero(), f"deposit cannot be negative: {raw}"
    return amount, None


@dataclass(frozen=True, slots=True)
class _Lookups:
    """Everything a row is resolved against, read once per file rather than once per row."""

    by_email: dict[str, Owner]
    by_name: dict[str, Owner]
    vessels: dict[str, Vessel]
    docks: dict[str, str]
    berths: BerthRepository
    plans: dict[str, str]


def import_contracts(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
    activate: bool = False,
) -> ImportResult:
    """Create one contract per row, resolved against the owners, boats and tariffs on file."""
    owners = OwnerRepository(connection, clock).list_all()
    by_email = {owner.email.casefold(): owner for owner in owners if owner.email}
    by_name = {owner.name.casefold(): owner for owner in owners}
    vessels = {
        vessel.registration.casefold(): vessel
        for vessel in VesselRepository(connection, clock).list_all()
    }
    docks = {dock.code.casefold(): dock.id for dock in DockRepository(connection, clock).list_all()}
    berths = BerthRepository(connection, clock)
    plans = {
        plan.code.casefold(): plan.id for plan in RatePlanRepository(connection, clock).list_all()
    }
    contracts = ContractRepository(connection, clock)
    lookups = _Lookups(
        by_email=by_email,
        by_name=by_name,
        vessels=vessels,
        docks=docks,
        berths=berths,
        plans=plans,
    )
    return run_import(
        connection,
        kind="contract",
        dry_run=dry_run,
        work=lambda: _create_rows(contracts, path, actor, lookups, activate=activate),
    )


def _owner_of(
    values: dict[str, str], by_email: dict[str, Owner], by_name: dict[str, Owner]
) -> Owner | None:
    """The owner a row names, by email first and by name when there is no email column."""
    email = values.get("owner", "").strip().casefold()
    if "@" in email:
        return by_email.get(email)
    return by_name.get(email)


@dataclass(frozen=True, slots=True)
class _Resolved:
    """A row that named an owner, a boat, a berth and a tariff this marina knows."""

    owner: Owner
    vessel: Vessel
    berth_id: str
    plan_id: str


def _resolve(values: dict[str, str], lookups: _Lookups) -> tuple[_Resolved | None, str | None]:
    """Find every record a row names, or say which one is missing."""
    owner = _owner_of(values, lookups.by_email, lookups.by_name)
    if owner is None:
        return None, f"no owner on file: {values.get('owner', '')}"
    registration = values.get("registration", "").strip().casefold()
    vessel = lookups.vessels.get(registration)
    if vessel is None:
        return None, f"no vessel on file: {registration}"
    if vessel.owner_id != owner.id:
        return None, f"{registration} belongs to another owner"
    dock_id = lookups.docks.get(values.get("dock", "").strip().casefold())
    if dock_id is None:
        return None, f"no dock on file: {values.get('dock', '')}"
    berth = lookups.berths.find_by_code(dock_id, values.get("berth", "").strip())
    if berth is None:
        return None, f"no berth on that dock: {values.get('berth', '')}"
    plan_id = lookups.plans.get(values.get("plan", "").strip().casefold())
    if plan_id is None:
        return None, f"no tariff on file: {values.get('plan', '')}"
    return _Resolved(owner=owner, vessel=vessel, berth_id=berth.id, plan_id=plan_id), None


def _create_rows(
    contracts: ContractRepository,
    path: Path,
    actor: str,
    lookups: _Lookups,
    *,
    activate: bool,
) -> tuple[list[str], list[RowFailure], int]:
    created: list[str] = []
    failures: list[RowFailure] = []
    for row in read_rows(path, COLUMNS):
        values = row.values
        resolved, problem = _resolve(values, lookups)
        if resolved is None:
            failures.append(RowFailure(line=row.line, reason=problem or "row", code="row"))
            continue
        try:
            start = parse_day(values.get("start", ""))
            end = parse_day(values.get("end", ""))
        except SliphavenError as error:
            failures.append(RowFailure(line=row.line, reason=str(error), code="date"))
            continue
        if end <= start:
            failures.append(
                RowFailure(
                    line=row.line, reason="a contract has to end after it starts", code="date"
                )
            )
            continue
        deposit, deposit_problem = _deposit(values)
        if deposit_problem is not None:
            failures.append(RowFailure(line=row.line, reason=deposit_problem, code="deposit"))
            continue
        try:
            contract = contracts.create(
                owner_id=resolved.owner.id,
                vessel_id=resolved.vessel.id,
                berth_id=resolved.berth_id,
                season=_season(start),
                period=DateRange(start, end),
                rate_plan_id=resolved.plan_id,
                deposit=deposit,
                actor=actor,
            )
            if activate:
                contracts.set_status(contract.id, ContractStatus.ACTIVE, actor=actor)
        except SliphavenError as error:
            failures.append(RowFailure(line=row.line, reason=str(error), code="row"))
            continue
        created.append(contract.id)
    return created, failures, 0
