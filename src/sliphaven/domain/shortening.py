"""A transient boat that leaves sooner than it booked.

A guest who takes three nights instead of five should not be billed for the two they never used, and
the berth should be free for somebody else from the morning they leave. Shortening moves the
departure, prices the nights that fall away at the plan the stay was booked on, and says whether an
invoice already went out for them, because that is the only case where money has to come back.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.pricing.stays import quote_stay
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Invoice, Stay
from sliphaven.spec.enums import InvoiceStatus, StayStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.stays import StayRepository


@dataclass(frozen=True, slots=True)
class StayShortening:
    """The stay as it now stands, the nights given up, and what they were worth."""

    stay: Stay
    removed: DateRange
    nights: int
    lines: tuple[ChargeLine, ...]
    billed: tuple[Invoice, ...]
    dry_run: bool

    @property
    def credit(self) -> Money:
        """What the nights that fell away were worth on the plan they were booked at."""
        if not self.lines:
            return Money.zero()
        return sum((line.amount for line in self.lines), start=self.lines[0].amount.zero())

    @property
    def needs_credit_note(self) -> bool:
        """True when the nights being given up have already been invoiced."""
        return bool(self.billed) and not self.credit.is_zero


def shorten_stay(
    connection: sqlite3.Connection,
    clock: Clock,
    stay_id: str,
    new_departure: date,
    *,
    actor: str,
    dry_run: bool = False,
) -> StayShortening:
    """Bring a stay's departure forward and value the nights it gives up."""
    with transaction(connection):
        stays = StayRepository(connection, clock)
        stay = stays.get(stay_id)
        if stay.status is StayStatus.CHECKED_OUT:
            raise RuleViolation("a stay that has left cannot be shortened", stay=stay_id)
        if stay.status is StayStatus.CANCELLED:
            raise RuleViolation("a cancelled stay cannot be shortened", stay=stay_id)
        if stay.berth_id is None:
            raise ValidationError("a stay with no berth cannot be shortened", stay=stay_id)
        if new_departure >= stay.period.end:
            raise ValidationError(
                "a shortening has to bring the departure forward",
                current=stay.period.end.isoformat(),
                given=new_departure.isoformat(),
            )
        if new_departure <= stay.period.start:
            raise ValidationError(
                "a stay has to keep at least one night",
                arrives=stay.period.start.isoformat(),
                given=new_departure.isoformat(),
            )
        kept = DateRange(stay.period.start, new_departure)
        if stay.status is StayStatus.CHECKED_IN and new_departure <= clock.today():
            raise RuleViolation(
                "a boat that is on the berth cannot leave before today",
                today=clock.today().isoformat(),
                given=new_departure.isoformat(),
            )
        plan = RatePlanRepository(connection, clock).get(stay.rate_plan_id)
        if kept.nights < plan.min_nights:
            raise RuleViolation(
                "the plan has a minimum stay this would fall below",
                plan=plan.code,
                minimum=plan.min_nights,
                kept=kept.nights,
            )
        removed = DateRange(new_departure, stay.period.end)
        berth = BerthRepository(connection, clock).get(stay.berth_id)
        lines = tuple(quote_stay(plan, berth, removed, liveaboard=stay.liveaboard))
        billed = tuple(
            invoice
            for invoice in InvoiceRepository(connection, clock).list_all(
                status=InvoiceStatus.ISSUED
            )
            if invoice.subject_kind == "stay"
            and invoice.subject_id == stay_id
            and invoice.period.overlaps(removed)
        )
        updated = stay if dry_run else stays.set_departure(stay_id, new_departure, actor=actor)
    return StayShortening(
        stay=updated,
        removed=removed,
        nights=removed.nights,
        lines=lines,
        billed=billed,
        dry_run=dry_run,
    )
