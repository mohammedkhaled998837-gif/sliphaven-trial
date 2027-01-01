"""Paying a season's bill in parts.

An owner who cannot pay in one go is a customer the marina can keep, if the office
writes the schedule down: which days, which amounts, and what happens when a day
passes without the money. The schedule is stored as rows rather than re-derived from
the invoice, because what was agreed is what was agreed even if the bill moves.

The split is arithmetic anyone can check: the outstanding balance divided by the
number of instalments, with the cents left over on the last one, so the parts add up
to the balance exactly and nobody pays a rounding difference.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Instalment, Invoice, PaymentPlan
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.plans import PlanRepository

MIN_INSTALMENTS = 2
MAX_INSTALMENTS = 12
MIN_REASON = 4


@dataclass(frozen=True, slots=True)
class PlanView:
    """The plan as it stands on a day: what is due, what has been met, what is behind."""

    plan: PaymentPlan
    invoice: Invoice
    instalments: tuple[Instalment, ...]
    paid: Money
    on: date

    @property
    def due_by_now(self) -> Money:
        """The instalments whose day has come."""
        return Money.sum(
            instalment.amount for instalment in self.instalments if instalment.due_on <= self.on
        )

    @property
    def behind(self) -> Money:
        """What the office should have collected by that day and has not."""
        shortfall = self.due_by_now - self.paid
        return shortfall if shortfall.cents > 0 else Money.zero()

    @property
    def on_track(self) -> bool:
        return self.behind.is_zero

    @property
    def next_due(self) -> Instalment | None:
        for instalment in self.instalments:
            if instalment.due_on > self.on:
                return instalment
        return None


def split_evenly(amount: Money, instalments: int) -> tuple[Money, ...]:
    """Divide the balance into equal parts, with the cents left over on the last one."""
    base = amount.cents // instalments
    if base <= 0:
        raise RuleViolation(
            "the balance is too small to split into that many instalments",
            cents=amount.cents,
            instalments=instalments,
        )
    parts = [Money(base) for _ in range(instalments - 1)]
    parts.append(Money(amount.cents - base * (instalments - 1)))
    return tuple(parts)


def agree_plan(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    instalments: int,
    every_days: int,
    reason: str,
    on: date,
    actor: str,
) -> PlanView:
    """Write down a schedule for one invoice, and refuse anything that would mislead."""
    if not MIN_INSTALMENTS <= instalments <= MAX_INSTALMENTS:
        raise ValidationError(
            "a plan splits the balance into between two and twelve parts",
            given=instalments,
            shortest=MIN_INSTALMENTS,
            longest=MAX_INSTALMENTS,
        )
    if not 1 <= every_days <= 90:
        raise ValidationError(
            "instalments fall between one and ninety days apart", given=every_days
        )
    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "a plan needs a reason somebody can act on", given=clean, shortest=MIN_REASON
        )
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        plans = PlanRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can be paid in instalments",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        if invoice.outstanding.is_zero:
            raise ConflictError("that invoice owes nothing", invoice=invoice.number)
        if plans.for_invoice(invoice.id) is not None:
            raise ConflictError("that invoice already has a plan", invoice=invoice.number)
        amounts = split_evenly(invoice.outstanding, instalments)
        plan = plans.create(
            invoice_id=invoice.id,
            instalments=instalments,
            every_days=every_days,
            reason=clean,
            agreed_on=on,
            amounts=amounts,
            actor=actor,
        )
        written = plans.instalments(plan.id)
    return PlanView(
        plan=plan,
        invoice=invoice,
        instalments=written,
        paid=invoice.paid,
        on=on,
    )


def cancel_plan(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    reason: str,
    on: date,
    actor: str,
) -> PaymentPlan:
    """Call off the arrangement: the schedule stays on file, the plan stops counting."""
    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "a cancelled plan needs a reason somebody can act on", given=clean, shortest=MIN_REASON
        )
    with transaction(connection):
        plans = PlanRepository(connection, clock)
        invoice = InvoiceRepository(connection, clock).get(invoice_id)
        plan = plans.for_invoice(invoice.id)
        if plan is None:
            raise ConflictError("that invoice has no plan in force", invoice=invoice.number)
        return plans.cancel(plan.id, reason=clean, on=on, actor=actor)


def revise_plan(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    instalments: int,
    every_days: int,
    reason: str,
    on: date,
    actor: str,
) -> PlanView:
    """Stretch or shorten a plan in force, counting from what is still owed.

    The old schedule is called off rather than edited: the days that were agreed were
    really agreed, and a record that quietly rewrites them cannot answer the question
    the office asks when a debt is disputed. The new plan splits the balance that is
    left, so a payment already made is not asked for twice.
    """
    with transaction(connection):
        plans = PlanRepository(connection, clock)
        invoice = InvoiceRepository(connection, clock).get(invoice_id)
        existing = plans.for_invoice(invoice.id)
        if existing is None:
            raise ConflictError("that invoice has no plan in force", invoice=invoice.number)
        plans.cancel(
            existing.id,
            reason=f"revised: {reason.strip()}"[:120],
            on=on,
            actor=actor,
        )
        return agree_plan(
            connection,
            clock,
            invoice.id,
            instalments=instalments,
            every_days=every_days,
            reason=reason,
            on=on,
            actor=actor,
        )


def plan_for(
    connection: sqlite3.Connection, clock: Clock, invoice_id: str, *, on: date
) -> PlanView | None:
    """The plan on an invoice as it stands on a day, or nothing when it has none."""
    plans = PlanRepository(connection, clock)
    plan = plans.for_invoice(invoice_id, on=on)
    if plan is None:
        return None
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    from dataclasses import replace

    from sliphaven.store.money_days import movements

    rows = movements(
        connection, "SELECT * FROM balances WHERE id=?", through=on, params=(invoice_id,)
    )
    if not rows:
        return None
    row = rows[0]
    invoice = replace(
        invoice,
        total=Money(row["total_cents"]),
        paid=Money(row["paid_cents"]),
        credited=Money(row["credited_cents"]),
        written_off=Money(row["written_off_cents"]),
    )
    return PlanView(
        plan=plan,
        invoice=invoice,
        instalments=plans.instalments(plan.id),
        paid=invoice.paid,
        on=on,
    )


@dataclass(frozen=True, slots=True)
class ScheduleRow:
    """One instalment as an owner reads it: when, how much, and whether it is met."""

    ordinal: int
    due_on: date
    amount: Money
    met: Money
    cumulative: Money

    @property
    def outstanding(self) -> Money:
        return self.amount - self.met if self.amount.cents > self.met.cents else Money.zero()


def schedule_for(view: PlanView) -> tuple[ScheduleRow, ...]:
    """The plan laid out instalment by instalment, with the money already received against it.

    An owner asking "what do I still owe and when" wants the schedule, not a balance: the money
    received is applied to the earliest instalments first, which is what the office would say
    out loud, and each row says how much of it is met.
    """
    rows: list[ScheduleRow] = []
    left = view.paid.cents
    cumulative = Money.zero()
    for instalment in sorted(view.instalments, key=lambda item: (item.due_on, item.ordinal)):
        cumulative = cumulative + instalment.amount
        met = min(max(left, 0), instalment.amount.cents)
        left -= met
        rows.append(
            ScheduleRow(
                ordinal=instalment.ordinal,
                due_on=instalment.due_on,
                amount=instalment.amount,
                met=Money(met),
                cumulative=cumulative,
            )
        )
    return tuple(rows)


def days_late_on_plan(view: PlanView) -> int:
    """How late the oldest unmet instalment is, in days, or zero when nothing is late.

    A plan that has slipped needs a number the office can say out loud: "your second instalment was
    due eleven days ago" lands differently from "you are behind".
    """
    if view.on_track:
        return 0
    met = view.paid.cents
    for row in sorted(view.instalments, key=lambda item: (item.due_on, item.ordinal)):
        if met >= row.amount.cents:
            met -= row.amount.cents
            continue
        return max(0, (view.on - row.due_on).days)
    return 0
