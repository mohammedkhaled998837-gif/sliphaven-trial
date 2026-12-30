"""Closing a stay: record the departure, price it, invoice it, post it.

A stay is billed once, at the counter, when the boat leaves. The invoice keeps
the booked period and the actual departure both, so a late departure can be
read back from the document rather than reconstructed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.posting import post_invoice
from sliphaven.domain.pricing.power import bill_power
from sliphaven.domain.pricing.stays import bill_stay
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Invoice, Stay
from sliphaven.spec.enums import StayStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.settings import (
    GRACE_DAYS,
    LATE_DEPARTURE_CENTS_PER_DAY,
    SettingsRepository,
)
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.water import WaterReadingRepository


@dataclass(frozen=True, slots=True)
class StayCloseResult:
    stay: Stay
    invoice: Invoice
    lines: tuple[ChargeLine, ...]


def close_stay(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    marina_id: str,
    stay_id: str,
    checked_out_on: date,
    actor: str,
) -> StayCloseResult:
    stays = StayRepository(connection, clock)
    stay = stays.get(stay_id)
    if stay.status is StayStatus.CHECKED_OUT:
        raise ConflictError("that stay is already closed", stay=stay_id)
    if stay.status is not StayStatus.CHECKED_IN:
        raise RuleViolation(
            "a stay must be checked in before it is closed",
            stay=stay_id,
            status=stay.status.value,
        )
    invoices = InvoiceRepository(connection, clock)
    existing = invoices.find("stay", stay_id, stay.period.start)
    if existing is not None:
        raise ConflictError("that stay is already invoiced", invoice=existing.number)
    with transaction(connection):
        closed = stays.check_out(stay_id, checked_out_on, actor=actor)
        lines = _price(connection, clock, marina_id, closed)
        total = Money.sum(line.amount for line in lines)
        if not lines or total.is_zero:
            raise ValidationError("a stay with nothing to charge cannot be invoiced", stay=stay_id)
        invoice = invoices.create(
            subject_kind="stay",
            subject_id=stay_id,
            period=closed.period,
            lines=lines,
            issue=True,
            actor=actor,
        )
        post_invoice(
            LedgerRepository(connection, clock), invoice_number=invoice.number, lines=lines
        )
    return StayCloseResult(stay=closed, invoice=invoice, lines=tuple(lines))


def _price(
    connection: sqlite3.Connection, clock: Clock, marina_id: str, stay: Stay
) -> list[ChargeLine]:
    plan = RatePlanRepository(connection, clock).get(stay.rate_plan_id)
    berth = BerthRepository(connection, clock).get(stay.berth_id)
    tiers = RatePlanRepository(connection, clock).tiers_for(plan.id)
    metered = (
        MeterRepository(connection, clock)
        .totals_for_period(subject_kind="stay", period=stay.period)
        .get(stay.id, 0)
    )
    power = (
        bill_power(metered, tiers, included_kwh_milli=plan.power_included_kwh_milli)
        if metered and tiers
        else None
    )
    water_litres = WaterReadingRepository(connection, clock).litres_for_stay(stay.id)
    settings = SettingsRepository(connection, clock)
    return bill_stay(
        stay,
        plan,
        berth,
        power=power,
        late_fee_per_day=settings.get_money(marina_id, LATE_DEPARTURE_CENTS_PER_DAY),
        grace_days=settings.get_int(marina_id, GRACE_DAYS),
        water_litres=water_litres,
    )
