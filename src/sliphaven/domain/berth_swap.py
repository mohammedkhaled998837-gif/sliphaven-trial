"""Two boats trading berths, in one move.

A swap is not two moves. Moving the first boat needs the second berth, which the second boat still
holds, so two moves one after the other are refused for the one thing a swap exists to do: the
office wants the big boat off the end of the dock and the little one onto it before the weekend, and
neither move can happen on its own. Both berths are valued against both boats first, then both are
written in a single transaction, so a marina never ends up with two boats on one berth because the
second check failed after the first move went in.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.domain.availability import conflicts_with, days_ahead, with_notes
from sliphaven.domain.fit import FitPolicy, evaluate_fit
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Contract, Stay
from sliphaven.spec.enums import ContractStatus, StayStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.common import record_audit
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository, OccupancyWindow
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.vessels import VesselRepository


@dataclass(frozen=True, slots=True)
class SwapSide:
    """One boat of the two, the berth it leaves and the berth it takes."""

    contract: Contract
    vessel_name: str
    left_code: str
    took_code: str


@dataclass(frozen=True, slots=True)
class StaySide:
    """One boat of the two, the berth it leaves and the berth it takes."""

    stay: Stay
    vessel_name: str
    left_code: str
    took_code: str


@dataclass(frozen=True, slots=True)
class StaySwap:
    """Both halves of a trade between two stays."""

    first: StaySide
    second: StaySide
    tide_mm: int
    dry_run: bool


@dataclass(frozen=True, slots=True)
class BerthSwap:
    """Both halves of a trade, and the tide the fit was valued at."""

    first: SwapSide
    second: SwapSide
    tide_mm: int
    dry_run: bool


def swap_contracts(
    connection: sqlite3.Connection,
    clock: Clock,
    first_id: str,
    second_id: str,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
    actor: str,
    dry_run: bool = False,
) -> BerthSwap:
    """Trade the berths of two contracts, both checks before either write."""
    contracts = ContractRepository(connection, clock)
    first = contracts.get(first_id)
    second = contracts.get(second_id)
    _require_swappable(first, second)
    berths = BerthRepository(connection, clock)
    first_code = berths.get(first.berth_id).code
    second_code = berths.get(second.berth_id).code
    windows = _other_windows(connection, clock, first, second)
    first_vessel = _require_usable(
        connection, clock, first, second.berth_id, policy, tide_mm, windows
    )
    second_vessel = _require_usable(
        connection, clock, second, first.berth_id, policy, tide_mm, windows
    )
    if not dry_run:
        with transaction(connection):
            contracts.set_berth(first.id, second.berth_id, actor=actor)
            contracts.set_berth(second.id, first.berth_id, actor=actor)
        first = contracts.get(first.id)
        second = contracts.get(second.id)
        _note_trade(
            connection,
            clock,
            actor,
            (first, second),
            (first_code, second_code),
            (first_vessel, second_vessel),
        )
    return BerthSwap(
        first=SwapSide(
            contract=first, vessel_name=first_vessel, left_code=first_code, took_code=second_code
        ),
        second=SwapSide(
            contract=second, vessel_name=second_vessel, left_code=second_code, took_code=first_code
        ),
        tide_mm=tide_mm,
        dry_run=dry_run,
    )


def swap_stays(
    connection: sqlite3.Connection,
    clock: Clock,
    first_id: str,
    second_id: str,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
    actor: str,
    dry_run: bool = False,
) -> StaySwap:
    """Trade the berths of two stays: the same trade as a season, for two boats in for the week."""
    stays = StayRepository(connection, clock)
    first = stays.get(first_id)
    second = stays.get(second_id)
    _require_stays_swappable(first, second)
    berths = BerthRepository(connection, clock)
    first_code = berths.get(first.berth_id).code
    second_code = berths.get(second.berth_id).code
    windows = _windows_between(connection, clock, "stay", (first, second))
    first_vessel = _check_side(
        connection, clock, first.vessel_id, first.period, second.berth_id, policy, tide_mm, windows
    )
    second_vessel = _check_side(
        connection, clock, second.vessel_id, second.period, first.berth_id, policy, tide_mm, windows
    )
    if not dry_run:
        with transaction(connection):
            stays.set_berth(first.id, second.berth_id, actor=actor)
            stays.set_berth(second.id, first.berth_id, actor=actor)
        first = stays.get(first.id)
        second = stays.get(second.id)
    return StaySwap(
        first=StaySide(
            stay=first, vessel_name=first_vessel, left_code=first_code, took_code=second_code
        ),
        second=StaySide(
            stay=second, vessel_name=second_vessel, left_code=second_code, took_code=first_code
        ),
        tide_mm=tide_mm,
        dry_run=dry_run,
    )


def _require_stays_swappable(first: Stay, second: Stay) -> None:
    """The refusals that are about the two bookings rather than the water."""
    if first.id == second.id:
        raise ValidationError("a stay cannot trade berths with itself", stay=first.id)
    for record in (first, second):
        if record.status in (StayStatus.CHECKED_OUT, StayStatus.CANCELLED):
            raise RuleViolation("a stay that has left cannot trade berths", stay=record.id)
    if first.berth_id == second.berth_id:
        raise ValidationError("both stays are already on the same berth", berth=first.berth_id)


def _windows_between(
    connection: sqlite3.Connection,
    clock: Clock,
    kind: str,
    records: tuple[Contract, Contract] | tuple[Stay, Stay],
) -> list[OccupancyWindow]:
    """Every claim on the yard except the two bookings doing the trading."""
    trading = {record.id for record in records}
    occupancy = OccupancyRepository(connection, clock)
    windows: list[OccupancyWindow] = []
    for record in records:
        for window in occupancy.windows(days_ahead(record.period, clock.today())):
            if window.kind == kind and window.ref_id in trading:
                continue
            if window in windows:
                continue
            windows.append(window)
    return windows


def _check_side(
    connection: sqlite3.Connection,
    clock: Clock,
    vessel_id: str,
    period: DateRange,
    target_id: str,
    policy: FitPolicy,
    tide_mm: int,
    windows: list[OccupancyWindow],
) -> str:
    """Check one boat against the berth it would take, and name the boat for the report."""
    berth = BerthRepository(connection, clock).get(target_id)
    vessel = VesselRepository(connection, clock).get(vessel_id)
    fit = evaluate_fit(vessel, berth, policy, tide_mm=tide_mm)
    if not fit.fits:
        raise RuleViolation(
            "the vessel does not fit the berth it would trade into",
            berth=berth.code,
            vessel=vessel.name,
            findings=[finding.code for finding in fit.findings],
        )
    conflicts = conflicts_with(berth, days_ahead(period, clock.today()), windows)
    if conflicts:
        raise RuleViolation(
            with_notes("the berth it would trade into is taken for part of the period", conflicts),
            berth=berth.code,
            conflicts=[str(window.period) for window in conflicts],
        )
    return vessel.name


def _note_trade(
    connection: sqlite3.Connection,
    clock: Clock,
    actor: str,
    records: tuple[Contract, Contract],
    codes: tuple[str, str],
    vessels: tuple[str, str],
) -> None:
    """Write the trade as one event: two moves on a trail do not say they were one decision."""
    first, second = records
    record_audit(
        connection,
        clock,
        actor,
        "berth.swap",
        "contract",
        first.id,
        {
            "first_vessel": vessels[0],
            "first_from": codes[0],
            "first_to": codes[1],
            "second_vessel": vessels[1],
            "second_from": codes[1],
            "second_to": codes[0],
            "second_contract": second.id,
        },
    )


def _require_swappable(first: Contract, second: Contract) -> None:
    """The refusals that are about the paperwork rather than the water."""
    if first.id == second.id:
        raise ValidationError("a contract cannot trade berths with itself", contract=first.id)
    for record in (first, second):
        if record.status is ContractStatus.TERMINATED:
            raise RuleViolation("a terminated contract cannot trade berths", contract=record.id)
    if first.berth_id == second.berth_id:
        raise ValidationError("both contracts are already on the same berth", berth=first.berth_id)


def _other_windows(
    connection: sqlite3.Connection,
    clock: Clock,
    first: Contract,
    second: Contract,
) -> list[OccupancyWindow]:
    """Every claim on the yard except the two contracts doing the trading.

    Their own windows would otherwise refuse the swap: each boat is sitting on the berth the other
    one is being offered.
    """
    trading = {first.id, second.id}
    occupancy = OccupancyRepository(connection, clock)
    windows: list[OccupancyWindow] = []
    for record in (first, second):
        for window in occupancy.windows(days_ahead(record.period, clock.today())):
            if window.kind == "contract" and window.ref_id in trading:
                continue
            if window in windows:
                continue
            windows.append(window)
    return windows


def _require_usable(
    connection: sqlite3.Connection,
    clock: Clock,
    record: Contract,
    target_id: str,
    policy: FitPolicy,
    tide_mm: int,
    windows: list[OccupancyWindow],
) -> str:
    """Check one boat against the berth it would take, and name the boat for the report."""
    berth = BerthRepository(connection, clock).get(target_id)
    vessel = VesselRepository(connection, clock).get(record.vessel_id)
    fit = evaluate_fit(vessel, berth, policy, tide_mm=tide_mm)
    if not fit.fits:
        raise RuleViolation(
            "the vessel does not fit the berth it would trade into",
            berth=berth.code,
            vessel=vessel.name,
            findings=[finding.code for finding in fit.findings],
        )
    conflicts = conflicts_with(berth, days_ahead(record.period, clock.today()), windows)
    if conflicts:
        raise RuleViolation(
            with_notes("the berth it would trade into is taken for part of the period", conflicts),
            berth=berth.code,
            conflicts=[str(window.period) for window in conflicts],
        )
    return vessel.name
