"""Putting next season's prices on the books.

A tariff is never edited in place: contracts and invoices already point at it,
and a rate that changes under them would rewrite history. A revision is a new
plan that starts on a date, and the marina is told how many contracts still run
on the old one so nobody is surprised when the new price does not appear on
their next invoice.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation
from sliphaven.money import Money
from sliphaven.spec.entities import RatePlan
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository


@dataclass(frozen=True, slots=True)
class PlanRevision:
    previous: RatePlan
    plan: RatePlan
    still_on_the_old_rate: int


def revise_plan(
    connection: sqlite3.Connection,
    clock: Clock,
    code: str,
    *,
    effective_from: date,
    actor: str,
    amount: Money | None = None,
    liveaboard_per_night: Money | None = None,
    water_per_night: Money | None = None,
    min_nights: int | None = None,
    new_code: str | None = None,
) -> PlanRevision:
    """Write a new version of a tariff that starts on a date."""
    plans = RatePlanRepository(connection, clock)
    previous = plans.find_by_code(code)
    if previous is None:
        raise RuleViolation("no rate plan with that code", code=code)
    if effective_from <= previous.effective_from:
        raise RuleViolation(
            "a revision has to start after the tariff it replaces",
            current=previous.effective_from.isoformat(),
            given=effective_from.isoformat(),
        )
    code_for_revision = (new_code or f"{previous.code}-{effective_from.year}").strip().upper()
    with transaction(connection):
        plan = plans.create(
            code=code_for_revision,
            berth_class=previous.berth_class,
            season=previous.season,
            unit=previous.unit,
            amount=amount if amount is not None else previous.amount,
            effective_from=effective_from,
            min_nights=min_nights if min_nights is not None else previous.min_nights,
            liveaboard_per_night=liveaboard_per_night
            if liveaboard_per_night is not None
            else previous.liveaboard_per_night,
            water_per_night=water_per_night
            if water_per_night is not None
            else previous.water_per_night,
            power_included_kwh_milli=previous.power_included_kwh_milli,
            actor=actor,
        )
        for tier in plans.tiers_for(previous.id):
            plans.add_tier(
                plan.id,
                ordinal=tier.ordinal,
                up_to_kwh_milli=tier.up_to_kwh_milli,
                cents_per_kwh=tier.cents_per_kwh,
            )
        still = sum(
            1
            for contract in ContractRepository(connection, clock).list_all()
            if contract.rate_plan_id == previous.id
        )
    return PlanRevision(previous=previous, plan=plan, still_on_the_old_rate=still)
