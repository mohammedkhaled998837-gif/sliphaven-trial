"""A boat that never came.

A booking that nobody turned up for still costs the marina the berth: it was
held off the market for those nights. The house rule is one night's berth fee,
charged and invoiced on the day the boat should have arrived, and the berth
released back to the marina from that moment.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.posting import post_invoice
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Invoice, Stay
from sliphaven.spec.enums import ChargeKind, RateUnit, StayStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.stays import StayRepository


@dataclass(frozen=True, slots=True)
class NoShowResult:
    stay: Stay
    invoice: Invoice
    charged: Money


def mark_no_show(
    connection: sqlite3.Connection,
    clock: Clock,
    stay_id: str,
    *,
    on: date,
    actor: str,
) -> NoShowResult:
    """Cancel a booking that never arrived and charge its first night."""
    stays = StayRepository(connection, clock)
    stay = stays.get(stay_id)
    if stay.status is not StayStatus.PLANNED:
        raise RuleViolation(
            "only a booking that was never checked in can be a no-show",
            stay=stay_id,
            status=stay.status.value,
        )
    if on < stay.period.start:
        raise ValidationError(
            "a no-show cannot be recorded before the boat was due",
            due=stay.period.start.isoformat(),
            given=on.isoformat(),
        )
    invoices = InvoiceRepository(connection, clock)
    existing = invoices.find("stay", stay_id, stay.period.start)
    if existing is not None:
        raise ConflictError("that stay is already invoiced", invoice=existing.number)
    plan = RatePlanRepository(connection, clock).get(stay.rate_plan_id)
    if plan.unit is not RateUnit.NIGHT:
        raise ValidationError(
            "a transient stay needs a nightly rate plan",
            plan=plan.code,
            unit=plan.unit.value,
        )
    berth = BerthRepository(connection, clock).get(stay.berth_id or "")
    with transaction(connection):
        cancelled = stays.set_status(stay_id, StayStatus.CANCELLED, actor=actor)
        lines = [
            ChargeLine(
                kind=ChargeKind.BERTH,
                description=f"Berth {berth.code}, no-show for the first night",
                quantity_milli=1000,
                unit_amount=plan.amount,
            )
        ]
        # The first night only: the rest of the booking goes back on the market.
        first_night = DateRange(stay.period.start, stay.period.start + timedelta(days=1))
        invoice = invoices.create(
            subject_kind="stay",
            subject_id=stay_id,
            period=first_night,
            lines=lines,
            issue=True,
            actor=actor,
        )
        post_invoice(
            LedgerRepository(connection, clock), invoice_number=invoice.number, lines=lines
        )
        # A booking that never arrived is not the same as one that was called off, and the
        # difference is what the office reads back at the end of a season.
        stays.audit(
            "stay.no_show",
            "stay",
            stay_id,
            {
                "due": stay.period.start.isoformat(),
                "nights_booked": stay.period.days,
                "charged_cents": lines[0].amount.cents,
                "invoice": invoice.number,
            },
            actor=actor,
        )
    return NoShowResult(stay=cancelled, invoice=invoice, charged=lines[0].amount)
