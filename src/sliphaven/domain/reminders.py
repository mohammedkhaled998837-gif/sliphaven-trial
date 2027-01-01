"""Which invoices the office should chase, and which it has already chased.

A reminder is not a money movement: it records a conversation the marina had
outside the tool. What it changes is the order the office works in, so the rule
here is about time rather than money: an invoice is due a reminder when it still
owes something and nobody has written about it for a while.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.domain.instalments import PlanView, plan_for
from sliphaven.errors import ConflictError
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice, Reminder
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.reminders import LADDER, ReminderRepository

DEFAULT_QUIET_DAYS = 14


@dataclass(frozen=True, slots=True)
class InvoiceToChase:
    """An invoice that still owes money and has not been written about lately."""

    invoice: Invoice
    last_sent: date | None
    days_since_issued: int
    reminders_sent: int = 0

    @property
    def never_chased(self) -> bool:
        return self.last_sent is None

    @property
    def next_step(self) -> str:
        """What the office would send next: first, second, final, or nothing left."""
        if self.reminders_sent >= len(LADDER):
            return "final notice sent"
        return LADDER[self.reminders_sent]


@dataclass(frozen=True, slots=True)
class PlanReminder:
    """A reminder about a plan, and what the owner was told was behind."""

    reminder: Reminder
    invoice: Invoice
    view: PlanView
    slip: Money


def remind_plan(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    channel: str,
    sent_on: date,
    note: str,
    actor: str,
) -> PlanReminder:
    """Write to an owner whose plan has slipped, and say which instalment slipped.

    A plan is an agreement, so the letter is not the ladder's next step: it names the
    instalment that was due, how much of it is missing and what is next. Chasing somebody
    who is keeping to the schedule is how a marina teaches an owner to stop answering.
    """
    view = plan_for(connection, clock, invoice_id, on=sent_on)
    if view is None:
        raise ConflictError(
            "that invoice has no plan; remind the invoice itself",
            invoice=invoice_id,
        )
    if view.on_track:
        raise ConflictError(
            "that owner is keeping to the plan; there is nothing to chase",
            invoice=view.invoice.number,
            next_due=view.next_due.due_on.isoformat() if view.next_due else "none",
        )
    slip = view.behind
    line = f"plan: {view.plan.instalments} instalments, {slip} behind" + (
        f"; {note.strip()}" if note.strip() else ""
    )
    reminder = ReminderRepository(connection, clock).record(
        invoice_id=view.invoice.id,
        sent_on=sent_on,
        channel=channel,
        note=line,
        actor=actor,
    )
    return PlanReminder(reminder=reminder, invoice=view.invoice, view=view, slip=slip)


def reminders_due(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    on: date | None = None,
    quiet_days: int = DEFAULT_QUIET_DAYS,
) -> tuple[InvoiceToChase, ...]:
    """Invoices to chase, oldest first: issued, owing, and quiet for long enough."""
    today = on or clock.today()
    cutoff = today - timedelta(days=quiet_days)
    invoices = InvoiceRepository(connection, clock)
    reminders = ReminderRepository(connection, clock)
    due: list[InvoiceToChase] = []
    from sliphaven.periods import DateRange

    for invoice in invoices.register(
        DateRange(date.min, today + timedelta(days=1)), status=InvoiceStatus.ISSUED
    ):
        if invoice.outstanding.cents <= 0:
            continue
        if invoice.disputed_as_of(today):
            # The office is already looking at it; chasing now reads as deafness.
            continue
        sent = [r for r in reminders.list_for_invoice(invoice.id) if r.sent_on <= today]
        last = sent[-1].sent_on if sent else None
        if last is not None and last > cutoff:
            continue
        issued_on = invoice.issued_on or invoice.period.end
        due.append(
            InvoiceToChase(
                invoice=invoice,
                last_sent=last,
                reminders_sent=len(sent),
                days_since_issued=max(0, (today - issued_on).days),
            )
        )
    due.sort(key=lambda item: (-item.days_since_issued, item.invoice.number))
    return tuple(due)
