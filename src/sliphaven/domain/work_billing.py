"""Putting the cost of a repair on the owner's bill.

A job is closed with what the contractor charged, and until somebody bills it the marina carries the
cost of a repair it did on an owner's berth. Billing takes a completed job and puts its cost on an
issued invoice as a charge, either as it stands or with the marina's margin added, and writes the
figure back on the work order so the same repair cannot reach an owner twice.

Four things are refused. An open job has no cost yet, a job that was already billed cannot be
billed again, an invoice that is settled has nothing to add a charge to, and a job done on one berth
cannot be charged to the invoice of another: that bills the wrong owner, and the wrong owner is the
one mistake a marina hears about from a lawyer.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.charges import add_charge
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import WorkOrder
from sliphaven.spec.enums import ChargeKind, WorkOrderStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.work_orders import WorkOrderRepository

MIN_REASON = 4


@dataclass(frozen=True, slots=True)
class BilledWork:
    """The job as it now stands, and the invoice the cost reached."""

    work: WorkOrder
    invoice_number: str
    charged: Money

    @property
    def margin(self) -> Money:
        """What the marina charged over what the contractor charged."""
        return self.charged - self.work.cost


def with_margin(cost: Money, markup_percent: Decimal) -> Money:
    """The price an owner is billed: the cost with the marina's margin on top."""
    if markup_percent < 0:
        raise ValidationError("a margin cannot be negative", given=str(markup_percent))
    charged = Decimal(cost.cents) * (Decimal(100) + markup_percent) / Decimal(100)
    return Money(int(charged.quantize(Decimal("1"), rounding=ROUND_HALF_UP)))


def _invoice_berth(connection: sqlite3.Connection, invoice: object) -> str | None:
    """The berth an invoice was raised against, through its contract or its stay."""
    subject_kind = getattr(invoice, "subject_kind", "")
    subject_id = getattr(invoice, "subject_id", "")
    if subject_kind == "contract":
        row = connection.execute(
            "SELECT berth_id FROM contracts WHERE id = ?", (subject_id,)
        ).fetchone()
    elif subject_kind == "stay":
        row = connection.execute(
            "SELECT berth_id FROM stays WHERE id = ?", (subject_id,)
        ).fetchone()
    else:
        return None
    return None if row is None else str(row[0])


def bill_work(
    connection: sqlite3.Connection,
    clock: Clock,
    work_id: str,
    *,
    invoice_id: str,
    reason: str,
    on: date,
    actor: str,
    markup_percent: Decimal = Decimal("0"),
    amount: Money | None = None,
) -> BilledWork:
    """Put a finished job's cost on an issued invoice and write it back on the job."""
    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "billing a job needs a line the owner can read", given=clean, shortest=MIN_REASON
        )
    if on > clock.today():
        raise ValidationError("a bill cannot be dated after today", given=on.isoformat())
    with transaction(connection):
        work = WorkOrderRepository(connection, clock).get(work_id)
        if work.status is not WorkOrderStatus.DONE:
            raise ConflictError(
                "only a finished job can be billed",
                work_order=work.id,
                status=work.status.value,
            )
        if work.was_billed:
            raise ConflictError("that job has already been billed", work_order=work.id)
        invoice = resolve.invoice(connection, clock, invoice_id)
        if invoice.outstanding.cents <= 0:
            raise RuleViolation(
                "that invoice is settled, so a charge has nowhere to go",
                invoice=invoice.number,
            )
        berth = _invoice_berth(connection, invoice)
        if work.berth_id is not None and berth is not None and berth != work.berth_id:
            raise RuleViolation(
                "that job was done on another berth than the invoice is for",
                work_order=work.id,
                invoice=invoice.number,
            )
        charged = amount if amount is not None else with_margin(work.cost, markup_percent)
        if charged.cents <= 0:
            raise ValidationError("a job with no cost is not worth a charge", work_order=work.id)
        add_charge(
            connection,
            clock,
            invoice.id,
            kind=ChargeKind.ADJUSTMENT,
            description=f"{clean} ({work.summary})",
            amount=charged,
            on=on,
            actor=actor,
        )
        billed = WorkOrderRepository(connection, clock).mark_billed(
            work.id,
            amount=charged,
            invoice_id=invoice.id,
            reason=clean,
            on=on,
            actor=actor,
        )
    return BilledWork(work=billed, invoice_number=invoice.number, charged=charged)
