"""An owner statement: what they were charged, what they paid, what is left.

The statement is built from issued invoices and their payments, so it always
agrees with the ledger: a balance here is the receivable the ledger carries for
that owner's invoices, not a second opinion.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import CreditNote, Invoice, Payment, Refund


@dataclass(frozen=True, slots=True)
class DepositMovement:
    """One deposit in or out, as it appears on the statement."""

    on: date
    contract_id: str
    kind: str
    amount: Money


def owner_deposits(connection: sqlite3.Connection, owner_id: str) -> list[DepositMovement]:
    """Attribute the deposit to the holder on its own business day."""
    return [
        DepositMovement(
            on=date.fromisoformat(row["moved_on"]),
            contract_id=row["contract_id"],
            kind=row["kind"],
            amount=Money(row["amount_cents"]),
        )
        for row in connection.execute(
            "SELECT * FROM owner_deposits WHERE owner_id=? ORDER BY moved_on,created_at,id",
            (owner_id,),
        )
    ]


@dataclass(frozen=True, slots=True)
class StatementFee:
    """One late fee charged inside the window, with the invoice it belongs to."""

    on: date
    invoice_number: str
    days_late: int
    rate_bps: int
    amount: Money


@dataclass(frozen=True, slots=True)
class StatementEntry:
    on: date
    reference: str
    description: str
    charge: Money
    payment: Money
    deposit: Money = field(default_factory=Money.zero)
    kind: str = "invoice"

    @property
    def balance_delta(self) -> Money:
        return self.charge - self.payment

    @property
    def deposit_delta(self) -> Money:
        return self.deposit if self.kind == "deposit" else -self.deposit


@dataclass(frozen=True, slots=True)
class Statement:
    owner_id: str
    period: tuple[date, date]
    entries: tuple[StatementEntry, ...]
    fees: tuple[StatementFee, ...] = ()
    deposit_before: Money = field(default_factory=Money.zero)

    @property
    def charged(self) -> Money:
        return Money.sum(entry.charge for entry in self.entries)

    @property
    def paid(self) -> Money:
        return Money.sum(entry.payment for entry in self.entries)

    @property
    def late_fees(self) -> Money:
        """How much of what was charged in this window is late fees.

        A fee is a line on its invoice, so it is already inside the charge on the
        entry above; this is the figure an owner asks for when they want to know
        how much of the bill is penalty rather than berthing.
        """
        return Money.sum(fee.amount for fee in self.fees)

    @property
    def balance(self) -> Money:
        return self.charged - self.paid

    @property
    def deposit_held(self) -> Money:
        """What the marina is holding for this owner at the end of the window."""
        return self.deposit_before + Money.sum(entry.deposit_delta for entry in self.entries)

    def running_balances(self) -> list[Money]:
        total = Money.zero()
        balances = []
        for entry in self.entries:
            total = total + entry.balance_delta
            balances.append(total)
        return balances


def _document_entries(
    invoices: list[Invoice], payments: list[Payment], start: date, end: date
) -> list[StatementEntry]:
    by_invoice = {invoice.id: invoice for invoice in invoices}
    entries: list[StatementEntry] = []
    for invoice in invoices:
        if invoice.issued_on is None or not (start <= invoice.issued_on < end):
            continue
        entries.append(
            StatementEntry(
                on=invoice.issued_on,
                reference=invoice.number,
                description=f"Invoice for {invoice.period}",
                charge=invoice.total,
                payment=Money.zero(),
            )
        )
    for payment in payments:
        if not (start <= payment.received_on < end):
            continue
        paid_invoice = by_invoice.get(payment.invoice_id)
        entries.append(
            StatementEntry(
                on=payment.received_on,
                reference=paid_invoice.number if paid_invoice else payment.invoice_id,
                description=f"Payment received ({payment.method})",
                charge=Money.zero(),
                payment=payment.amount,
                kind="payment",
            )
        )
    return entries


def build_statement(
    owner_id: str,
    invoices: list[Invoice],
    payments: list[Payment],
    *,
    start: date,
    end: date,
    deposits: list[DepositMovement] | None = None,
    fees: list[StatementFee] | None = None,
    connection: sqlite3.Connection | None = None,
) -> Statement:
    """Assemble one owner's statement for a window, oldest first.

    The window is dated by transaction date: an invoice belongs to the day it was
    issued and a payment to the day it was received, not to the period they cover.
    A statement for May therefore shows the invoice raised in May, whenever it was
    raised for.
    """
    if end < start:
        raise ValidationError("a statement window ends before it starts")
    if connection is not None:
        entries = [
            StatementEntry(
                on=item.on,
                reference=item.reference,
                description=item.description,
                charge=item.charge,
                payment=item.settled + item.written,
                kind="invoice" if item.charge.cents else "payment",
            )
            for item in _posted_entries(connection, invoices, end)
            if start <= item.on < end
        ]
    else:
        entries = _document_entries(invoices, payments, start, end)
    for movement in deposits or []:
        if not (start <= movement.on < end):
            continue
        received = movement.kind in ("received", "restored")
        entries.append(
            StatementEntry(
                on=movement.on,
                reference=movement.contract_id,
                description="Deposit received" if received else "Deposit refunded",
                charge=Money.zero(),
                payment=Money.zero(),
                deposit=movement.amount,
                kind="deposit" if received else "refund",
            )
        )
    entries.sort(key=lambda entry: (entry.on, entry.reference))
    in_window = tuple(fee for fee in fees or [] if start <= fee.on < end)
    return Statement(
        owner_id=owner_id,
        period=(start, end),
        entries=tuple(entries),
        fees=in_window,
        deposit_before=_deposit_before(deposits or [], start),
    )


def _deposit_before(deposits: list[DepositMovement], day: date) -> Money:
    """What was already held on the morning the window opened."""
    return Money.sum(
        movement.amount if movement.kind in ("received", "restored") else -movement.amount
        for movement in deposits
        if movement.on < day
    )


@dataclass(frozen=True, slots=True)
class AccountFee:
    """One late fee, as the account shows it beside the bill it was charged on."""

    on: date
    invoice_number: str
    days_late: int
    rate_bps: int
    amount: Money


@dataclass(frozen=True, slots=True)
class AccountNote:
    """A dated fact on an account that moves no money but explains it."""

    on: date
    reference: str
    description: str


@dataclass(frozen=True, slots=True)
class AccountEntry:
    """One line of an owner's account: money owed, money settled, money held."""

    on: date
    reference: str
    description: str
    charge: Money
    settled: Money
    held: Money = field(default_factory=Money.zero)
    written: Money = field(default_factory=Money.zero)

    @property
    def balance_delta(self) -> Money:
        return self.charge - self.settled - self.written


@dataclass(frozen=True, slots=True)
class AccountStatement:
    """Everything one owner owes, paid and has on deposit across a window."""

    owner_id: str
    owner_name: str
    period: tuple[date, date]
    entries: tuple[AccountEntry, ...]
    written_off: Money = field(default_factory=Money.zero)
    opening: Money = field(default_factory=Money.zero)
    deposit_before: Money = field(default_factory=Money.zero)

    @property
    def charged(self) -> Money:
        return Money.sum(entry.charge for entry in self.entries)

    @property
    def settled(self) -> Money:
        return Money.sum(entry.settled for entry in self.entries)

    @property
    def balance(self) -> Money:
        """What moved on the account inside the window: charges less settlements."""
        return self.charged - self.settled - self.written_off

    @property
    def closing(self) -> Money:
        """What the owner owes at the end of the window, brought forward included."""
        return self.opening + self.balance

    @property
    def deposit_held(self) -> Money:
        return self.deposit_before + Money.sum(entry.held for entry in self.entries)

    def running_balances(self) -> list[Money]:
        total = self.opening
        balances: list[Money] = []
        for entry in self.entries:
            total = total + entry.balance_delta
            balances.append(total)
        return balances


def _charge_entries(invoices: list[Invoice], start: date, end: date) -> list[AccountEntry]:
    """The bills raised inside the window, on the day each was issued."""
    return [
        AccountEntry(
            on=invoice.issued_on,
            reference=invoice.number,
            description=f"invoice for {invoice.period}",
            charge=invoice.total,
            settled=Money.zero(),
        )
        for invoice in invoices
        if invoice.issued_on is not None and start <= invoice.issued_on <= end
    ]


def _payment_entries(
    payments: list[Payment], by_invoice: dict[str, Invoice], start: date, end: date
) -> list[AccountEntry]:
    """The money received inside the window, named by the bill it settled."""
    return [
        AccountEntry(
            on=payment.received_on,
            reference=by_invoice[payment.invoice_id].number
            if payment.invoice_id in by_invoice
            else payment.invoice_id,
            description=f"paid by {payment.method}",
            charge=Money.zero(),
            settled=payment.amount,
        )
        for payment in payments
        if start <= payment.received_on <= end
    ]


def _refund_entries(
    refunds: list[Refund], by_invoice: dict[str, Invoice], start: date, end: date
) -> list[AccountEntry]:
    """Money handed back: it goes onto the account as owed again."""
    return [
        AccountEntry(
            on=refund.refunded_on,
            reference=by_invoice[refund.invoice_id].number
            if refund.invoice_id in by_invoice
            else refund.invoice_id,
            description=f"refunded by {refund.method}: {refund.reason}",
            charge=refund.amount,
            settled=Money.zero(),
        )
        for refund in refunds
        if start <= refund.refunded_on <= end
    ]


def _credit_entries(
    credits: list[CreditNote], by_invoice: dict[str, Invoice], start: date, end: date
) -> list[AccountEntry]:
    """Credit notes: money the marina decided it had charged too much."""
    return [
        AccountEntry(
            on=note.issued_on,
            reference=note.number,
            description=f"credit note: {note.reason}",
            charge=Money.zero(),
            settled=note.amount,
        )
        for note in credits
        if start <= note.issued_on <= end
    ]


def _fee_entries(fees: list[AccountFee], start: date, end: date) -> list[AccountEntry]:
    """Late fees, named but not counted again: they are already inside the bill."""
    return [
        AccountEntry(
            on=fee.on,
            reference=fee.invoice_number,
            description=(
                f"late fee inside the bill: {fee.days_late} day(s) late at "
                f"{fee.rate_bps / 100:.2f}% a year, {fee.amount} charged"
            ),
            charge=Money.zero(),
            settled=Money.zero(),
        )
        for fee in fees
        if start <= fee.on <= end
    ]


def _note_entries(notes: list[AccountNote], start: date, end: date) -> list[AccountEntry]:
    """Facts that explain the account without moving it: a charge typed on, a fee waived."""
    return [
        AccountEntry(
            on=note.on,
            reference=note.reference,
            description=note.description,
            charge=Money.zero(),
            settled=Money.zero(),
        )
        for note in notes
        if start <= note.on <= end
    ]


def _deposit_entries(deposits: list[DepositMovement], start: date, end: date) -> list[AccountEntry]:
    """Deposit movements, on their own column so they never mix with the bill."""
    return [
        AccountEntry(
            on=movement.on,
            reference=movement.contract_id,
            description=f"deposit {movement.kind}",
            charge=Money.zero(),
            settled=Money.zero(),
            held=movement.amount if movement.kind in ("received", "restored") else -movement.amount,
        )
        for movement in deposits
        if start <= movement.on <= end
    ]


def _posted_entries(
    connection: sqlite3.Connection, invoices: list[Invoice], end: date
) -> list[AccountEntry]:
    """One entry per document or adjustment, including reversals of old documents."""
    import json

    from sliphaven.store.money_days import movements

    rows = movements(
        connection,
        """
       SELECT m.day,m.number,m.event,m.description,n.number AS credit_number,
              i.period_start,i.period_end,r.method,
              sum(m.amount_cents) AS charge,sum(m.paid+m.credited) AS settled,
              sum(m.written) AS written
       FROM movements m LEFT JOIN credit_notes n ON n.id=m.id AND m.event='credit'
       JOIN invoices i ON i.id=m.invoice_id
       LEFT JOIN refunds r ON r.id=m.id AND m.event='refund'
       WHERE m.invoice_id IN (SELECT value FROM json_each(?))
       GROUP BY m.invoice_id,m.day,m.event,
                CASE WHEN m.event IN ('bill','void') THEN '' ELSE m.id END
       ORDER BY m.day,m.number,m.event,m.id
       """,
        through=end,
        params=(json.dumps([i.id for i in invoices]),),
    )
    entries = []
    for row in rows:
        event = row["event"]
        description = {
            "bill": f"invoice for {row['period_start']}..{row['period_end']}",
            "void": "Invoice voided",
            "payment": "paid by",
            "credit": "credit note",
            "refund": f"refunded by {row['method']}:",
            "write_off": "written off",
            "recovery": "write-off reversed",
        }.get(event, event)
        if event == "meter":
            description = row["description"]
        elif event not in ("bill", "void"):
            description += f" {row['description']}"
        entries.append(
            AccountEntry(
                on=date.fromisoformat(row["day"]),
                reference=row["credit_number"] or row["number"],
                description=description,
                charge=Money(-row["settled"] if event == "refund" else row["charge"]),
                settled=Money.zero() if event == "refund" else Money(row["settled"]),
                written=Money(row["written"]),
            )
        )
    return entries


def build_account_statement(
    *,
    owner_id: str,
    owner_name: str,
    invoices: list[Invoice],
    payments: list[Payment],
    refunds: list[Refund],
    credits: list[CreditNote],
    start: date,
    end: date,
    deposits: list[DepositMovement] | None = None,
    fees: list[AccountFee] | None = None,
    notes: list[AccountNote] | None = None,
    connection: sqlite3.Connection | None = None,
) -> AccountStatement:
    """Assemble one owner's account for a closed window of days.

    The window is dated by transaction: an invoice belongs to the day it was issued, a
    payment to the day it was received, and a refund to the day it went back. An invoice
    raised before the window and paid inside it therefore shows its payment and not its
    charge, which is what a running account means.
    """
    if end < start:
        raise ValidationError("an account window ends before it starts")
    by_invoice = {invoice.id: invoice for invoice in invoices}
    if connection is not None:
        posted = _posted_entries(connection, invoices, end)
        opening = Money.sum(item.balance_delta for item in posted if item.on < start)
        entries = [item for item in posted if item.on >= start]
        written_off = Money.sum(item.written for item in entries)
    else:
        opening = _balance_before(invoices, payments, refunds, credits, start)
        written_off = Money.sum(invoice.written_off for invoice in invoices)
        entries = [
            *_charge_entries(invoices, start, end),
            *_payment_entries(payments, by_invoice, start, end),
            *_refund_entries(refunds, by_invoice, start, end),
            *_credit_entries(credits, by_invoice, start, end),
        ]
    entries.extend(
        [
            *_fee_entries(fees or [], start, end),
            *_note_entries(notes or [], start, end),
            *_deposit_entries(deposits or [], start, end),
        ]
    )
    entries.sort(key=lambda entry: (entry.on, entry.reference))
    return AccountStatement(
        owner_id=owner_id,
        owner_name=owner_name,
        period=(start, end),
        entries=tuple(entries),
        written_off=written_off,
        opening=opening,
        deposit_before=_deposit_before(deposits or [], start),
    )


def _balance_before(
    invoices: list[Invoice],
    payments: list[Payment],
    refunds: list[Refund],
    credits: list[CreditNote],
    day: date,
) -> Money:
    """What the owner owed on the morning the window opened.

    An account without this figure answers the wrong question: an owner who asks what they
    owe wants the balance carried in from before, not just the month's movement.
    """
    charged = Money.sum(
        invoice.total
        for invoice in invoices
        if invoice.issued_on is not None and invoice.issued_on < day
    )
    settled = Money.sum(payment.amount for payment in payments if payment.received_on < day)
    refunded = Money.sum(refund.amount for refund in refunds if refund.refunded_on < day)
    credited = Money.sum(note.amount for note in credits if note.issued_on < day)
    written_off = Money.sum(
        invoice.written_off
        for invoice in invoices
        if invoice.issued_on is not None and invoice.issued_on < day
    )
    return charged + refunded - settled - credited - written_off


@dataclass(frozen=True, slots=True)
class OwnerBalance:
    """One owner's account at the end of a window, without the lines behind it."""

    owner_id: str
    owner_name: str
    opening: Money
    charged: Money
    settled: Money
    written_off: Money
    deposit_held: Money

    @property
    def closing(self) -> Money:
        return self.opening + self.charged - self.settled - self.written_off


def owner_balances(
    connection: sqlite3.Connection, clock: Clock, period: DateRange
) -> list[OwnerBalance]:
    """Every owner's balance across a window, largest closing balance first.

    This is the sheet the office reads at the end of a month: what each owner owed coming
    in, what moved, and what they owe going out. It reads the same records ``report
    account`` prints, so the two cannot disagree about one owner.
    """
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository
    from sliphaven.store.repositories.invoices import InvoiceRepository
    from sliphaven.store.repositories.owners import OwnerRepository
    from sliphaven.store.repositories.payments import PaymentRepository
    from sliphaven.store.repositories.refunds import RefundRepository

    invoices_by_owner = InvoiceRepository(connection, clock)
    payments = PaymentRepository(connection, clock)
    refunds = RefundRepository(connection, clock)
    credits = CreditNoteRepository(connection, clock)
    balances: list[OwnerBalance] = []
    for owner in OwnerRepository(connection, clock).list_all():
        invoices = invoices_by_owner.list_for_owner(owner.id)
        ids = [invoice.id for invoice in invoices]
        movements = owner_deposits(connection, owner.id)
        found = build_account_statement(
            owner_id=owner.id,
            owner_name=owner.name,
            invoices=invoices,
            payments=payments.for_invoices(ids),
            refunds=list(refunds.for_invoices(ids)),
            credits=credits.for_invoices(ids),
            start=period.start,
            end=period.end - timedelta(days=1),
            connection=connection,
            deposits=movements,
        )
        balances.append(
            OwnerBalance(
                owner_id=owner.id,
                owner_name=owner.name,
                opening=found.opening,
                charged=found.charged,
                settled=found.settled,
                written_off=found.written_off,
                deposit_held=found.deposit_held,
            )
        )
    balances.sort(key=lambda row: (-row.closing.cents, row.owner_name))
    return balances


@dataclass(frozen=True, slots=True)
class AgedOwnerBalance:
    """One owner's closing balance, split by how long it has been owed."""

    owner_id: str
    owner_name: str
    buckets: dict[str, Money]

    @property
    def owed(self) -> Money:
        return Money.sum(self.buckets.values())

    @property
    def oldest(self) -> str:
        """The oldest bucket that still holds money, for a one-line answer."""
        for name in ("90+", "61-90", "31-60", "0-30"):
            if not self.buckets[name].is_zero:
                return name
        return "nothing owed"


def aged_owner_balances(
    connection: sqlite3.Connection, clock: Clock, period: DateRange
) -> list[AgedOwnerBalance]:
    """Age every owner's balance at the end of a window, largest debt first.

    The sheet answers the question the plain balance cannot: how much of what is owed has
    been owed for a season. It ages each invoice from the day it was issued, against the
    money that had actually arrived by the last day of the window.
    """
    from sliphaven.domain.reports.aging import aged_at
    from sliphaven.store.repositories.invoices import InvoiceRepository
    from sliphaven.store.repositories.owners import OwnerRepository

    invoices_repository = InvoiceRepository(connection, clock)
    aged: list[AgedOwnerBalance] = []
    for owner in OwnerRepository(connection, clock).list_all():
        invoices = invoices_repository.list_for_owner(owner.id)
        report = aged_at(connection, invoices, period.end - timedelta(days=1))
        aged.append(
            AgedOwnerBalance(owner_id=owner.id, owner_name=owner.name, buckets=dict(report.buckets))
        )
    aged.sort(key=lambda row: (-row.owed.cents, row.owner_name))
    return aged


def contract_account(
    connection: sqlite3.Connection, clock: Clock, contract_id: str, period: DateRange
) -> AccountStatement:
    """One berth's account: what was billed on the contract, paid, and held for it.

    An owner with two berths asks what each one costs, and an office closing a contract asks
    the same question before it hands the deposit back. The account is built from the
    contract's own invoices, so nothing from another berth leaks into it.
    """
    from sliphaven.store.repositories.contracts import ContractRepository
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository
    from sliphaven.store.repositories.deposits import DepositRepository
    from sliphaven.store.repositories.invoices import InvoiceRepository
    from sliphaven.store.repositories.owners import OwnerRepository
    from sliphaven.store.repositories.payments import PaymentRepository
    from sliphaven.store.repositories.refunds import RefundRepository

    contract = ContractRepository(connection, clock).get(contract_id)
    transfer = connection.execute(
        "SELECT seller FROM ownership_changes WHERE contract_id=? AND day>=? ORDER BY seq LIMIT 1",
        (contract.id, period.end.isoformat()),
    ).fetchone()
    holder = transfer["seller"] if transfer else contract.owner_id
    owner_name = next(
        (
            owner.name
            for owner in OwnerRepository(connection, clock).list_all()
            if owner.id == holder
        ),
        holder,
    )
    invoices = InvoiceRepository(connection, clock).list_for_subject("contract", contract.id)
    ids = [invoice.id for invoice in invoices]
    movements = [
        DepositMovement(
            on=movement.moved_on,
            contract_id=contract.id,
            kind=movement.kind,
            amount=movement.amount,
        )
        for movement in DepositRepository(connection, clock).movements(contract.id)
    ]
    return build_account_statement(
        owner_id=holder,
        owner_name=owner_name,
        invoices=invoices,
        payments=PaymentRepository(connection, clock).for_invoices(ids),
        refunds=list(RefundRepository(connection, clock).for_invoices(ids)),
        credits=CreditNoteRepository(connection, clock).for_invoices(ids),
        start=period.start,
        end=period.end - timedelta(days=1),
        connection=connection,
        deposits=movements,
    )


@dataclass(frozen=True, slots=True)
class AgedDockBalance:
    """One dock's debt, split by how long it has been owed."""

    dock_id: str
    dock_name: str
    buckets: dict[str, Money]

    @property
    def owed(self) -> Money:
        return Money.sum(self.buckets.values())


def aged_dock_balances(
    connection: sqlite3.Connection, clock: Clock, period: DateRange
) -> list[AgedDockBalance]:
    """Age each dock's debt at the end of a window, largest debt first.

    A marina repairs by dock and prices by dock, so the debt has to be readable that way: one
    pontoon with a season of arrears is a conversation about that pontoon, not about the marina.
    """
    from sliphaven.domain.reports.aging import aged_at
    from sliphaven.store.repositories.docks import DockRepository
    from sliphaven.store.repositories.invoices import InvoiceRepository

    invoices_repository = InvoiceRepository(connection, clock)
    aged: list[AgedDockBalance] = []
    for dock in DockRepository(connection, clock).list_all():
        invoices = invoices_repository.list_for_dock(dock.id)
        report = aged_at(connection, invoices, period.end - timedelta(days=1))
        aged.append(
            AgedDockBalance(dock_id=dock.id, dock_name=dock.name, buckets=dict(report.buckets))
        )
    aged.sort(key=lambda row: (-row.owed.cents, row.dock_name))
    return aged


def aged_series(
    connection: sqlite3.Connection, clock: Clock, *, months: int, ending: DateRange
) -> list[tuple[str, dict[str, Money], Money]]:
    """The aged debt at the end of each month in a window, oldest first.

    One month says how old the debt is; the series says whether it is getting older, which is the
    question the office asks when the same names keep appearing in the ninety-day column. Each
    month is aged as of its own last day against the money that had arrived by then.
    """
    from sliphaven.periods import month_bounds

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    year, month = ending.start.year, ending.start.month
    wanted: list[tuple[str, DateRange]] = []
    for _ in range(months):
        bounds = month_bounds(year, month)
        wanted.append((bounds.start.strftime("%Y-%m"), bounds))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    wanted.reverse()
    series: list[tuple[str, dict[str, Money], Money]] = []
    for label, bounds in wanted:
        rows = aged_owner_balances(connection, clock, bounds)
        buckets = {
            name: Money.sum(row.buckets[name] for row in rows)
            for name in ("0-30", "31-60", "61-90", "90+")
        }
        series.append((label, buckets, Money.sum(buckets.values())))
    return series


def owner_trend(
    connection: sqlite3.Connection,
    clock: Clock,
    owner_id: str,
    *,
    months: int,
    ending: DateRange,
) -> list[tuple[str, OwnerBalance]]:
    """One owner's balance at the end of each month in a window, oldest first.

    An owner who asks "is this getting better" wants their own row repeated by month, not the
    marina's. Each month is read with the same arithmetic as ``report accounts``, so a month here
    matches the sheet there for the same owner.
    """
    from sliphaven.periods import month_bounds

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    year, month = ending.start.year, ending.start.month
    wanted: list[DateRange] = []
    for _ in range(months):
        wanted.append(month_bounds(year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    wanted.reverse()
    series: list[tuple[str, OwnerBalance]] = []
    for period in wanted:
        found = next(
            (row for row in owner_balances(connection, clock, period) if row.owner_id == owner_id),
            None,
        )
        if found is None:
            continue
        series.append((period.start.strftime("%Y-%m"), found))
    return series
