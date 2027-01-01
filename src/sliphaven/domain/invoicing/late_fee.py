"""A fee for money that arrived late.

The marina's rule is written down as arithmetic anyone can check: the fee is the
outstanding balance times an annual rate in basis points, charged for each day the
invoice is past its due date, prorated over a 365-day year. The grace period the
marina sets decides the day an invoice becomes late at all.

Nothing here guesses. An invoice that is not issued, one with nothing left to pay,
one that is not late yet, and one that has already been charged today are all
refused with a message that says which of those it is.

The fee accrues on the balance the invoice started with, not on the balance a
previous fee left behind. A sweep that runs every morning has to charge the day's
worth only: the whole fee for the days so far, less what has already been charged.
Reading the running total would charge the first day again every morning and grow
the balance it is charged on, which is money taken from an owner by arithmetic
rather than by a decision.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.domain.instalments import plan_for
from sliphaven.domain.reports.overdue import overdue_invoices
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import Account, ChargeKind, InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository

#: The year the rate is spread over. A marina that wants a 30-day month says so by
#: picking the rate; the arithmetic stays one shape so two invoices agree.
DAYS_IN_YEAR = 365
BASIS_POINTS = 10_000


@dataclass(frozen=True, slots=True)
class LateFee:
    invoice: Invoice
    charged_on: date
    due_on: date
    days_late: int
    rate_bps: int
    amount: Money
    principal: Money
    accrued: Money


def due_on(invoice: Invoice, grace_days: int) -> date:
    """The day an invoice becomes late: its issue date plus the grace period."""
    if invoice.issued_on is None:
        raise ConflictError("a draft invoice is not due yet", invoice=invoice.number)
    return invoice.issued_on + timedelta(days=max(grace_days, 0))


def amount_for(outstanding: Money, *, days_late: int, rate_bps: int) -> Money:
    """The fee, rounded to the nearest cent, half up."""
    numerator = outstanding.cents * rate_bps * days_late
    denominator = BASIS_POINTS * DAYS_IN_YEAR
    return Money((numerator * 2 + denominator) // (2 * denominator))


@dataclass(frozen=True, slots=True)
class Accrual:
    """What the fee has come to by a day, and what of it is still to charge."""

    principal: Money
    charged: Money
    days_late: int
    rate_bps: int
    accrued: Money

    @property
    def due(self) -> Money:
        """The part not charged yet. A day already paid for is not charged again."""
        remainder = self.accrued - self.charged
        return remainder if remainder.cents > 0 else Money.zero()


def _refuse_charge(
    invoice: Invoice,
    *,
    on: date,
    grace_days: int,
    rate_bps: int,
    charged: Money,
    on_plan: bool,
    stop_after_days: int | None,
) -> tuple[Money, int, date]:
    """The balance, the days late and the due day, or the refusal that stops a charge."""
    if rate_bps <= 0:
        raise ValidationError("a late fee rate has to be positive", given_bps=rate_bps)
    if rate_bps > BASIS_POINTS:
        # A rate over 100% a year is a typo in basis points, not a decision, and
        # charging it would take money from an owner that nobody meant to take.
        raise ValidationError(
            "a late fee rate cannot exceed 100% a year", given_bps=rate_bps, limit_bps=BASIS_POINTS
        )
    if invoice.status is not InvoiceStatus.ISSUED:
        raise ConflictError(
            "only an issued invoice can be charged a late fee",
            invoice=invoice.number,
            status=invoice.status.value,
        )
    if on_plan:
        # A schedule agreed with the office is not a debt being ignored: charging a
        # penalty while the owner keeps to it punishes the arrangement the marina
        # itself offered. A plan that slips stops being on track and the fee resumes.
        raise ConflictError(
            "that invoice is on a payment plan and up to date",
            invoice=invoice.number,
        )
    if invoice.disputed:
        # A penalty for not paying a bill the office is already checking is the
        # mistake an owner remembers, so the dispute stops the clock.
        raise ConflictError(
            "that invoice is disputed; settle the dispute first",
            invoice=invoice.number,
            reason=invoice.dispute_reason,
        )
    if invoice.outstanding.is_zero:
        raise ConflictError("nothing is outstanding on that invoice", invoice=invoice.number)
    # The fees charged so far sit in the invoice total, so the balance they would
    # be charged on again is the outstanding less those fees.
    principal = invoice.outstanding - charged
    if principal.cents <= 0:
        raise ConflictError(
            "nothing but late fees is outstanding on that invoice", invoice=invoice.number
        )
    late_on = due_on(invoice, grace_days)
    days_late = (on - late_on).days
    if days_late <= 0:
        raise RuleViolation(
            "that invoice is not late yet",
            invoice=invoice.number,
            due_on=late_on.isoformat(),
            days_late=days_late,
        )
    if stop_after_days is not None and days_late > stop_after_days:
        # A marina that stops charging after a while has decided the debt is a
        # collection matter, not an interest matter. Charging past that line would
        # make the balance grow where nobody is looking.
        raise RuleViolation(
            "that invoice is past the day the marina stops charging a fee",
            invoice=invoice.number,
            days_late=days_late,
            stop_after_days=stop_after_days,
        )
    return principal, days_late, late_on


def additions(connection: sqlite3.Connection, invoice: Invoice, on: date) -> list[tuple[int, int]]:
    """Offsets for increases still outstanding, measured from issue."""
    from sliphaven.store.money_days import open_amounts

    parts = open_amounts(connection, on, by_issue=True, invoice_id=invoice.id).get(invoice.id, [])
    return [
        (amount, (day - invoice.issued_on).days)
        for day, kind, amount in reversed(parts)
        if kind != "late_fee" and invoice.issued_on and day > invoice.issued_on
    ]


def _earned(principal: Money, days: int, rate: int, later: list[tuple[int, int]] | None) -> Money:
    """Settle oldest principal first, and round the sum of cent-days once."""
    left = principal.cents
    weighted = left * days
    for amount, offset in later or ():
        portion = min(left, amount)
        weighted -= portion * min(offset, days)
        left -= portion
    return amount_for(Money(weighted), days_late=1, rate_bps=rate)


def accrual_for(
    invoice: Invoice,
    *,
    on: date,
    grace_days: int,
    rate_bps: int,
    charged: Money | None = None,
    on_plan: bool = False,
    stop_after_days: int | None = None,
    later: list[tuple[int, int]] | None = None,
) -> Accrual:
    """The fee this invoice has earned by ``on``, or a refusal saying why not."""
    already = charged if charged is not None else Money.zero()
    principal, days_late, _late_on = _refuse_charge(
        invoice,
        on=on,
        grace_days=grace_days,
        rate_bps=rate_bps,
        charged=already,
        on_plan=on_plan,
        stop_after_days=stop_after_days,
    )
    accrued = _earned(principal, days_late, rate_bps, later)
    if accrued.is_zero:
        raise RuleViolation(
            "the fee rounds to nothing at that rate",
            invoice=invoice.number,
            days_late=days_late,
            rate_bps=rate_bps,
        )
    return Accrual(
        principal=principal,
        charged=already,
        days_late=days_late,
        rate_bps=rate_bps,
        accrued=accrued,
    )


def fee_still_due(
    outstanding: Money,
    *,
    charged: Money,
    days_late: int,
    rate_bps: int,
    later: list[tuple[int, int]] | None = None,
) -> Money:
    """What a sweep would charge today, for a report that quotes without charging.

    The same arithmetic the charge uses, so the figure the office reads and the
    figure that lands on the invoice cannot drift apart.
    """
    principal = outstanding - charged
    if principal.cents <= 0 or days_late <= 0 or rate_bps <= 0:
        return Money.zero()
    accrued = _earned(principal, days_late, rate_bps, later)
    remainder = accrued - charged
    return remainder if remainder.cents > 0 else Money.zero()


def late_fee_for(
    invoice: Invoice,
    *,
    on: date,
    grace_days: int,
    rate_bps: int,
    charged: Money | None = None,
    on_plan: bool = False,
    stop_after_days: int | None = None,
    later: list[tuple[int, int]] | None = None,
) -> LateFee:
    """The fee to charge now: what the days have earned, less what is charged."""
    accrual = accrual_for(
        invoice,
        later=later,
        on=on,
        grace_days=grace_days,
        rate_bps=rate_bps,
        charged=charged,
        on_plan=on_plan,
        stop_after_days=stop_after_days,
    )
    if accrual.due.is_zero:
        raise RuleViolation(
            "those days have already been charged",
            invoice=invoice.number,
            days_late=accrual.days_late,
            accrued_cents=accrual.accrued.cents,
            charged_cents=accrual.charged.cents,
        )
    return LateFee(
        invoice=invoice,
        charged_on=on,
        due_on=due_on(invoice, grace_days),
        days_late=accrual.days_late,
        rate_bps=rate_bps,
        amount=accrual.due,
        principal=accrual.principal,
        accrued=accrual.accrued,
    )


def charge_late_fee(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    on: date,
    grace_days: int,
    rate_bps: int,
    actor: str,
    dry_run: bool = False,
    stop_after_days: int | None = None,
) -> LateFee:
    """Charge the fee onto the invoice: one line, one posting, one record."""
    invoices = InvoiceRepository(connection, clock)
    fees = LateFeeRepository(connection, clock)
    with transaction(connection):
        invoice = invoices.get(invoice_id)
        if fees.charged_on(invoice.id, on):
            raise ConflictError(
                "that invoice has already been charged a late fee today",
                invoice=invoice.number,
                charged_on=on.isoformat(),
            )
        fee = late_fee_for(
            invoice,
            later=additions(connection, invoice, on),
            on=on,
            grace_days=grace_days,
            rate_bps=rate_bps,
            charged=fees.total_for_invoice(invoice.id),
            on_plan=_kept_plan(connection, clock, invoice.id, on),
            stop_after_days=stop_after_days,
        )
        if dry_run:
            return fee
        invoices.add_charge_line(
            invoice.id,
            kind=ChargeKind.LATE_FEE,
            description=(f"Late fee to day {fee.days_late} at {rate_bps / 100:.2f}% a year"),
            amount=fee.amount,
            on=on,
            actor=actor,
        )
        fees.record(
            invoice_id=invoice.id,
            charged_on=on,
            days_late=fee.days_late,
            rate_bps=rate_bps,
            amount=fee.amount,
            actor=actor,
        )
        LedgerRepository(connection, clock).post(
            (
                LedgerEntryInput(Account.RECEIVABLE, debit=fee.amount),
                LedgerEntryInput(Account.LATE_FEE_REVENUE, credit=fee.amount),
            ),
            on=on,
            memo=f"Late fee on invoice {invoice.number}",
        )
    return fee


def _kept_plan(connection: sqlite3.Connection, clock: Clock, invoice_id: str, on: date) -> bool:
    """True when a payment plan covers the invoice and the owner is keeping to it."""
    view = plan_for(connection, clock, invoice_id, on=on)
    return view is not None and view.on_track


@dataclass(frozen=True, slots=True)
class LateFeeBatch:
    """What one sweep over the overdue list charged, and what it left alone."""

    charged: tuple[LateFee, ...]
    already_charged: tuple[str, ...]
    up_to_date: tuple[str, ...] = ()
    disputed: tuple[str, ...] = ()
    on_plan: tuple[str, ...] = ()
    too_old: tuple[str, ...] = ()

    @property
    def total(self) -> Money:
        return Money.sum(fee.amount for fee in self.charged)


def charge_overdue_late_fees(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    on: date,
    grace_days: int,
    rate_bps: int,
    actor: str,
    dry_run: bool = False,
    stop_after_days: int | None = None,
) -> LateFeeBatch:
    """Charge the fee on every overdue invoice that has not been charged today.

    An invoice that has already been charged today is left alone rather than
    refused: a sweep run twice in one morning is an ordinary mistake, and the
    second run should cost nothing. So is an invoice whose days are all paid for
    already, which is a different reason and is reported as a different list: one
    means the office ran the sweep twice, the other means there is nothing to take.
    """
    fees = LateFeeRepository(connection, clock)
    invoices = InvoiceRepository(connection, clock)
    charged: list[LateFee] = []
    already: list[str] = []
    settled: list[str] = []
    under_dispute: list[str] = []
    on_plan: list[str] = []
    too_old: list[str] = []
    totals = fees.totals()
    for overdue in overdue_invoices(connection, today=on, grace_days=grace_days):
        document = invoices.get(overdue.invoice_id)
        if document.disputed:
            under_dispute.append(overdue.number)
            continue
        if _kept_plan(connection, clock, overdue.invoice_id, on):
            on_plan.append(overdue.number)
            continue
        if stop_after_days is not None and overdue.days_late > stop_after_days:
            too_old.append(overdue.number)
            continue
        if fees.charged_on(overdue.invoice_id, on):
            already.append(overdue.number)
            continue
        if fee_still_due(
            min(
                document.outstanding,
                overdue.principal + totals.get(overdue.invoice_id, Money.zero()),
            ),
            charged=totals.get(overdue.invoice_id, Money.zero()),
            days_late=overdue.days_late,
            later=overdue.later,
            rate_bps=rate_bps,
        ).is_zero:
            settled.append(overdue.number)
            continue
        charged.append(
            charge_late_fee(
                connection,
                clock,
                overdue.invoice_id,
                on=on,
                grace_days=grace_days,
                rate_bps=rate_bps,
                actor=actor,
                dry_run=dry_run,
                stop_after_days=stop_after_days,
            )
        )
    return LateFeeBatch(
        charged=tuple(charged),
        already_charged=tuple(already),
        up_to_date=tuple(settled),
        disputed=tuple(under_dispute),
        on_plan=tuple(on_plan),
        too_old=tuple(too_old),
    )


#: A reason short enough to be meaningless is not a reason.
MIN_WAIVE_REASON = 6


def waive_late_fee(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    amount: Money,
    *,
    reason: str,
    on: date,
    actor: str,
) -> Invoice:
    """Waive part of the late fees charged on an invoice, with the reason on the record.

    A fee is charged by arithmetic and waived by judgement: the pump was down, the owner was
    ill, the office sent the bill late. The waiver is written on the fee rows so the next
    sweep cannot charge the same money again, and it is paid for with a credit note so the
    invoice owes less and the revenue reverses the way a credit already does.
    """
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository
    from sliphaven.store.repositories.late_fees import LateFeeRepository

    clean = reason.strip()
    if len(clean) < MIN_WAIVE_REASON:
        raise ValidationError(
            "a waiver needs a reason somebody can read",
            given=clean,
            shortest=MIN_WAIVE_REASON,
        )
    if amount.cents <= 0:
        raise ValidationError("a waiver must be positive", given=str(amount))
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        fees = LateFeeRepository(connection, clock)
        charged = fees.for_invoice(invoice_id)
        available = Money.sum(record.amount - record.waived for record in charged)
        if amount > available:
            raise RuleViolation(
                "that is more than the fees still standing on this invoice",
                invoice=invoice.number,
                available=str(available),
                given=str(amount),
            )
        left = amount.cents
        for record in charged:
            if left <= 0:
                break
            room = record.amount.cents - record.waived.cents
            if room <= 0:
                continue
            take = min(room, left)
            fees.waive(record.id, Money(take), on=on, reason=clean)
            left -= take
        CreditNoteRepository(connection, clock).issue(
            invoice_id=invoice_id,
            amount=amount,
            reason=f"late fee waived: {clean}",
            revenue_kind=ChargeKind.LATE_FEE,
            issued_on=on,
            actor=actor,
        )
        return invoices.get(invoice_id)


@dataclass(frozen=True, slots=True)
class AccrualLine:
    """What one invoice has earned in late fees by a day, and whether it would be charged."""

    invoice_number: str
    owner_name: str
    days_late: int
    fee: Money
    blocked_by: str

    @property
    def chargeable(self) -> bool:
        return not self.blocked_by


def accrual_preview(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    on: date,
    rate_bps: int,
    grace_days: int,
    stop_after_days: int | None = None,
) -> list[AccrualLine]:
    """What a sweep would charge today, invoice by invoice, without charging anything.

    The office reads this before it runs the sweep, because a fee charged is a conversation with
    an owner and a fee not charged is nothing at all. An invoice a sweep would skip says why, so
    nobody wonders whether the command missed it.
    """
    from sliphaven.domain.instalments import plan_for
    from sliphaven.store.repositories.late_fees import LateFeeRepository

    fees = LateFeeRepository(connection, clock)
    totals = fees.totals(as_of=on)
    lines: list[AccrualLine] = []
    invoices = InvoiceRepository(connection, clock)
    for overdue in overdue_invoices(connection, today=on, grace_days=grace_days):
        invoice = invoices.get(overdue.invoice_id)
        charged = totals.get(invoice.id, Money.zero())
        view = plan_for(connection, clock, invoice.id, on=on)
        fee = fee_still_due(
            overdue.principal + charged,
            charged=charged,
            days_late=overdue.days_late,
            later=overdue.later,
            rate_bps=rate_bps,
        )
        blocked = ""
        if invoice.disputed_as_of(on):
            blocked = "under dispute"
        elif view is not None and view.on_track:
            blocked = "on a plan being kept"
        elif stop_after_days is not None and overdue.days_late > stop_after_days:
            blocked = f"past {stop_after_days} days, a collection matter"
        lines.append(
            AccrualLine(
                invoice_number=invoice.number,
                owner_name=overdue.owner_name,
                days_late=overdue.days_late,
                fee=fee,
                blocked_by=blocked,
            )
        )
    lines.sort(key=lambda line: (-line.fee.cents, line.invoice_number))
    return lines
