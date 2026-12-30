"""Renewing a seasonal contract into the next season.

A renewal is a new contract, not an extension: the season, the tariff and the
dates all change, and the old document keeps its own history. The new contract
is a draft, so it still has to pass activation like any other.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, season_bounds
from sliphaven.spec.entities import Contract, RatePlan
from sliphaven.spec.enums import BerthClass, ContractStatus, DocumentKind, RateUnit, Season
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.common import require_actor
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.settings import REQUIRE_INSURANCE_TO_RENEW, SettingsRepository
from sliphaven.store.repositories.vessel_documents import VesselDocumentRepository


@dataclass(frozen=True, slots=True)
class RenewalQuote:
    """What next season would cost, and what would stop it being drafted.

    The office quotes a renewal on the phone before it drafts anything, so the quote has to carry
    both halves: the money at the tariff in force, and the reasons the renewal command would refuse.
    """

    contract_id: str
    season: Season
    window: DateRange
    plan: RatePlan | None
    monthly: Money
    months: int
    deposit: Money
    insurance_expires_on: date | None
    blockers: tuple[str, ...]

    @property
    def total(self) -> Money:
        return Money(self.monthly.cents * self.months)

    @property
    def clear(self) -> bool:
        """True when nothing on the list would stop the renewal."""
        return not self.blockers


def next_season(period: DateRange) -> tuple[Season, DateRange]:
    """The season that follows the one ``period`` sits in."""
    _, current = season_bounds(period.end - timedelta(days=1))
    name, following = season_bounds(current.end)
    return Season.parse(name), following


def renew_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    *,
    actor: str,
    plan_code: str | None = None,
    force_reason: str | None = None,
) -> Contract:
    """Draft the next season's contract for the same berth and vessel."""
    with transaction(connection):
        repository = ContractRepository(connection, clock)
        contract = repository.get(contract_id)
        if contract.status is ContractStatus.DRAFT:
            raise RuleViolation(
                "a draft contract is not in force yet, so it has nothing to renew",
                contract=contract_id,
            )
        season, window = next_season(contract.period)
        _check_insurance(connection, clock, contract, window, actor, force_reason)
        for other in repository.list_all(berth_id=contract.berth_id):
            if other.id == contract.id:
                continue
            if other.status in (ContractStatus.ACTIVE, ContractStatus.SUSPENDED):
                continue
            if other.period.overlaps(window):
                raise ConflictError(
                    "that berth already has a contract for the next season",
                    contract=other.id,
                    period=str(other.period),
                )
        plan = _plan_for(connection, clock, contract, season, window, plan_code)
        return repository.create(
            owner_id=contract.owner_id,
            vessel_id=contract.vessel_id,
            berth_id=contract.berth_id,
            season=season,
            period=window,
            rate_plan_id=plan.id,
            deposit=contract.deposit,
            actor=actor,
        )


def _plan_for(
    connection: sqlite3.Connection,
    clock: Clock,
    contract: Contract,
    season: Season,
    window: DateRange,
    plan_code: str | None,
) -> RatePlan:
    """The monthly tariff the next season would be billed at, or a refusal saying why not."""
    plans = RatePlanRepository(connection, clock)
    if plan_code is not None:
        plan = plans.find_by_code(plan_code)
        if plan is None:
            raise RuleViolation("no rate plan with that code", code=plan_code)
    else:
        plan = plans.resolve(
            berth_class=_berth_class(connection, clock, contract.berth_id),
            season=season,
            unit=RateUnit.MONTH,
            on=window.start,
        )
        if plan is None:
            raise ValidationError(
                "no monthly tariff is in force for the next season",
                season=season.value,
                from_date=window.start.isoformat(),
            )
    if plan.season is not season:
        raise ValidationError(
            "that tariff belongs to another season",
            plan=plan.code,
            plan_season=plan.season.value,
            season=season.value,
        )
    return plan


def months_in(window: DateRange) -> int:
    """How many monthly bills a season covers, counted on the calendar.

    A season runs from the first of one month to the first of another, so counting the month
    boundaries between them is exact and needs no proration.
    """
    months = 0
    cursor = date(window.start.year, window.start.month, 1)
    while cursor < window.end:
        months += 1
        cursor = date(cursor.year + (cursor.month // 12), cursor.month % 12 + 1, 1)
    return months


def quote_renewal(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    *,
    plan_code: str | None = None,
) -> RenewalQuote:
    """What the next season would come to, and everything that would stop it.

    Nothing is written: this is the number the office says on the phone, and the list of what has
    to be sorted out before the renewal can be drafted.
    """
    repository = ContractRepository(connection, clock)
    contract = repository.get(contract_id)
    if contract.status is ContractStatus.DRAFT:
        raise RuleViolation(
            "a draft contract is not in force yet, so it has nothing to renew",
            contract=contract_id,
        )
    season, window = next_season(contract.period)
    blockers: list[str] = []
    plan: RatePlan | None = None
    try:
        plan = _plan_for(connection, clock, contract, season, window, plan_code)
    except (RuleViolation, ValidationError) as refused:
        blockers.append(refused.message)
    for other in repository.list_all(berth_id=contract.berth_id):
        if other.id == contract.id or other.status in (
            ContractStatus.ACTIVE,
            ContractStatus.SUSPENDED,
        ):
            continue
        if other.period.overlaps(window):
            blockers.append(
                f"berth {contract.berth_id} already has contract {other.id} for {window}"
            )
            break
    marina_id = MarinaRepository(connection, clock).require_first().id
    needs_insurance = (
        SettingsRepository(connection, clock).get_int(marina_id, REQUIRE_INSURANCE_TO_RENEW) == 1
    )
    insurance = VesselDocumentRepository(connection, clock).find(
        contract.vessel_id, DocumentKind.INSURANCE
    )
    expires_on = insurance.expires_on if insurance is not None else None
    if needs_insurance and (expires_on is None or expires_on < window.start):
        blockers.append(
            "the boat's insurance does not cover the season"
            + (f", it runs out on {expires_on.isoformat()}" if expires_on is not None else "")
        )
    monthly = plan.amount if plan is not None else Money.zero()
    return RenewalQuote(
        contract_id=contract.id,
        season=season,
        window=window,
        plan=plan,
        monthly=monthly,
        months=months_in(window),
        deposit=contract.deposit,
        insurance_expires_on=expires_on,
        blockers=tuple(blockers),
    )


def _berth_class(connection: sqlite3.Connection, clock: Clock, berth_id: str) -> BerthClass:
    return BerthRepository(connection, clock).get(berth_id).berth_class


def renewal_window(day: date) -> DateRange:
    """The season window a renewal started on ``day`` would cover."""
    return season_bounds(day)[1]


def _check_insurance(
    connection: sqlite3.Connection,
    clock: Clock,
    contract: Contract,
    window: DateRange,
    actor: str,
    force_reason: str | None,
) -> None:
    """Refuse to draft the next season when the marina asked for the papers first.

    A marina that turns this on has decided it will not carry a boat it cannot
    claim against, and the office can still take the boat by writing down why.
    """
    marina_id = MarinaRepository(connection, clock).require_first().id
    if SettingsRepository(connection, clock).get_int(marina_id, REQUIRE_INSURANCE_TO_RENEW) != 1:
        return
    insurance = VesselDocumentRepository(connection, clock).find(
        contract.vessel_id, DocumentKind.INSURANCE
    )
    if insurance is not None and insurance.expires_on >= window.start:
        return
    if force_reason is not None and force_reason.strip():
        ContractRepository(connection, clock).audit(
            "contract.renew_forced",
            "contract",
            contract.id,
            {"reason": force_reason.strip(), "season": str(window)},
            actor=require_actor(actor),
        )
        return
    raise RuleViolation(
        "that boat's insurance does not cover the season being renewed",
        contract=contract.id,
        season=str(window),
        insurance=insurance.expires_on.isoformat() if insurance is not None else "none on file",
    )
