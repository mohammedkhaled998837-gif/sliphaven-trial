"""Taking a deposit and giving it back.

A deposit is not income: the marina holds it and owes it back at the end of the
season, so it sits as a liability until the contract closes. Both movements post
a balanced pair in one group, so the trial balance shows what is held without
anyone having to remember it.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.enums import Account
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.common import require_bill_issued
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.deposits import (
    KIND_APPLIED,
    KIND_FORFEITED,
    KIND_RECEIVED,
    KIND_REFUNDED,
    KIND_RESTORED,
    DepositRepository,
)
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository


def take_deposit(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    amount: Money,
    *,
    moved_on: date,
    actor: str,
) -> Money:
    """Record a deposit received; return what is now held for the contract."""
    if amount.cents <= 0:
        raise ValidationError("a deposit must be positive", given=str(amount))
    with transaction(connection):
        contract = ContractRepository(connection, clock).get(contract_id)
        deposits = DepositRepository(connection, clock)
        held = deposits.held(contract_id)
        if held + amount > contract.deposit:
            raise RuleViolation(
                "that is more than the deposit agreed on the contract",
                agreed=str(contract.deposit),
                held=str(held),
                given=str(amount),
            )
        deposits.record(
            contract_id=contract_id,
            kind=KIND_RECEIVED,
            amount=amount,
            moved_on=moved_on,
            actor=actor,
        )
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(account=Account.CASH, debit=amount),
                LedgerEntryInput(account=Account.CUSTOMER_DEPOSITS, credit=amount),
            ],
            on=moved_on,
            memo=f"deposit received on {contract_id}",
        )
        return deposits.held(contract_id)


def refund_deposit(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    amount: Money,
    *,
    moved_on: date,
    actor: str,
) -> Money:
    """Give a deposit back; return what is still held afterwards."""
    if amount.cents <= 0:
        raise ValidationError("a refund must be positive", given=str(amount))
    with transaction(connection):
        ContractRepository(connection, clock).get(contract_id)
        deposits = DepositRepository(connection, clock)
        held = deposits.held(contract_id)
        if amount > held:
            raise RuleViolation(
                "that is more than the marina is holding",
                held=str(held),
                given=str(amount),
            )
        deposits.record(
            contract_id=contract_id,
            kind=KIND_REFUNDED,
            amount=amount,
            moved_on=moved_on,
            actor=actor,
        )
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(account=Account.CUSTOMER_DEPOSITS, debit=amount),
                LedgerEntryInput(account=Account.CASH, credit=amount),
            ],
            on=moved_on,
            memo=f"deposit refunded on {contract_id}",
        )
        return deposits.held(contract_id)


#: A reason short enough to be meaningless is not a reason.
MIN_FORFEIT_REASON = 6


def forfeit_deposit(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    amount: Money,
    *,
    reason: str,
    moved_on: date,
    actor: str,
) -> Money:
    """Keep part of a deposit as revenue, with the reason on the record.

    The money never leaves the marina: the liability falls by the amount kept and the
    revenue rises by the same, so the trial balance still adds up. What it buys is a
    repair, a lost key or a bill nobody paid, and the owner is told which in writing.
    """
    if amount.cents <= 0:
        raise ValidationError("a forfeit must be positive", given=str(amount))
    clean = reason.strip()
    if len(clean) < MIN_FORFEIT_REASON:
        raise ValidationError(
            "a forfeit needs a reason the owner can read",
            given=clean,
            shortest=MIN_FORFEIT_REASON,
        )
    with transaction(connection):
        ContractRepository(connection, clock).get(contract_id)
        deposits = DepositRepository(connection, clock)
        held = deposits.held(contract_id)
        if amount > held:
            raise RuleViolation(
                "that is more than the marina is holding",
                held=str(held),
                given=str(amount),
            )
        deposits.record(
            contract_id=contract_id,
            kind=KIND_FORFEITED,
            amount=amount,
            moved_on=moved_on,
            actor=actor,
            reason=clean,
        )
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(account=Account.CUSTOMER_DEPOSITS, debit=amount),
                LedgerEntryInput(account=Account.OTHER_REVENUE, credit=amount),
            ],
            on=moved_on,
            memo=f"deposit forfeited on {contract_id}: {clean}",
        )
        return deposits.held(contract_id)


def restore_deposit(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    amount: Money,
    *,
    reason: str,
    moved_on: date,
    actor: str,
) -> Money:
    """Put a kept deposit back on the liability, because the forfeit was wrong.

    A forfeit is a judgement, and judgements get revisited. The revenue falls by the amount
    given back and the liability rises by the same, so the books say the money is the
    owner's again without paying out cash the marina never owed. What was never kept cannot
    be restored, and the reason goes on the record beside the forfeit it answers.
    """
    if amount.cents <= 0:
        raise ValidationError("a restoration must be positive", given=str(amount))
    clean = reason.strip()
    if len(clean) < MIN_FORFEIT_REASON:
        raise ValidationError(
            "a restoration needs a reason somebody can read",
            given=clean,
            shortest=MIN_FORFEIT_REASON,
        )
    with transaction(connection):
        ContractRepository(connection, clock).get(contract_id)
        deposits = DepositRepository(connection, clock)
        kept = deposits.forfeited_net(contract_id)
        if amount > kept:
            raise RuleViolation(
                "that is more than was kept out of this deposit",
                kept=str(kept),
                given=str(amount),
            )
        deposits.record(
            contract_id=contract_id,
            kind=KIND_RESTORED,
            amount=amount,
            moved_on=moved_on,
            actor=actor,
            reason=clean,
        )
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(account=Account.OTHER_REVENUE, debit=amount),
                LedgerEntryInput(account=Account.CUSTOMER_DEPOSITS, credit=amount),
            ],
            on=moved_on,
            memo=f"deposit forfeit restored on {contract_id}: {clean}",
        )
        return deposits.held(contract_id)


def apply_deposit(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    invoice_id: str,
    amount: Money,
    *,
    moved_on: date,
    actor: str,
) -> tuple[Money, Money]:
    """Put held deposit money against an invoice the contract still owes.

    The owner already paid this money; applying it settles the berth without the marina sending cash
    back and chasing the balance in the same week. The deposit liability falls and the receivable
    falls with it, so the trial balance stays square and the owner's account comes down once.

    Returns the deposit still held and the invoice's outstanding balance afterwards.
    """
    if amount.cents <= 0:
        raise ValidationError("an application must be positive", given=str(amount))
    with transaction(connection):
        contract = ContractRepository(connection, clock).get(contract_id)
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if invoice.subject_kind != "contract" or invoice.subject_id != contract.id:
            raise RuleViolation(
                "that invoice is not this contract's",
                contract=contract_id,
                invoice=invoice.number,
            )
        if invoice.status.value != "issued":
            raise RuleViolation(
                "only an issued invoice can take a deposit",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        require_bill_issued(invoice, moved_on)
        deposits = DepositRepository(connection, clock)
        held = deposits.held(contract_id)
        if amount > held:
            raise RuleViolation(
                "that is more than is held on this contract",
                held=str(held),
                given=str(amount),
            )
        if amount > invoice.outstanding:
            raise RuleViolation(
                "that is more than the invoice still owes",
                invoice=invoice.number,
                outstanding=str(invoice.outstanding),
                given=str(amount),
            )
        deposits.record(
            contract_id=contract_id,
            kind=KIND_APPLIED,
            amount=amount,
            moved_on=moved_on,
            actor=actor,
            reason=f"applied to invoice {invoice.number}",
        )
        invoices.apply_payment(invoice.id, amount)
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(account=Account.CUSTOMER_DEPOSITS, debit=amount),
                LedgerEntryInput(account=Account.RECEIVABLE, credit=amount),
            ],
            on=moved_on,
            memo=f"deposit applied to invoice {invoice.number}",
        )
        return deposits.held(contract_id), invoices.get(invoice_id).outstanding


def unapply_deposit(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    invoice_id: str,
    amount: Money,
    *,
    reason: str,
    moved_on: date,
    actor: str,
) -> tuple[Money, Money]:
    """Put applied money back on the deposit, because it went to the wrong invoice.

    The office applied a deposit to the wrong month, or to an invoice the owner was already paying
    by transfer. Undoing it puts the money back on the liability and the invoice back to owing what
    it owed, in one move, with the reason on the record beside both figures.
    """
    if amount.cents <= 0:
        raise ValidationError("an unapplication must be positive", given=str(amount))
    clean = reason.strip()
    if len(clean) < MIN_FORFEIT_REASON:
        raise ValidationError(
            "undoing an application needs a reason somebody can read",
            given=clean,
            shortest=MIN_FORFEIT_REASON,
        )
    with transaction(connection):
        contract = ContractRepository(connection, clock).get(contract_id)
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if invoice.subject_kind != "contract" or invoice.subject_id != contract.id:
            raise RuleViolation(
                "that invoice is not this contract's",
                contract=contract_id,
                invoice=invoice.number,
            )
        applied = _applied_to(connection, contract_id, invoice.number)
        if amount > applied:
            raise RuleViolation(
                "that is more than was applied to that invoice",
                invoice=invoice.number,
                applied=str(applied),
                given=str(amount),
            )
        deposits = DepositRepository(connection, clock)
        deposits.record(
            contract_id=contract_id,
            kind=KIND_RESTORED,
            amount=amount,
            moved_on=moved_on,
            actor=actor,
            reason=f"application to {invoice.number} undone: {clean}",
        )
        invoices.release_payment(invoice.id, amount)
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(account=Account.RECEIVABLE, debit=amount),
                LedgerEntryInput(account=Account.CUSTOMER_DEPOSITS, credit=amount),
            ],
            on=moved_on,
            memo=f"deposit application undone on invoice {invoice.number}: {clean}",
        )
        return deposits.held(contract_id), invoices.get(invoice_id).outstanding


def _applied_to(connection: sqlite3.Connection, contract_id: str, number: str) -> Money:
    """What the deposit movements say went onto one invoice."""
    row = connection.execute(
        """
        SELECT coalesce(sum(m.paid),0) applied
        FROM money_movements m JOIN invoices i ON i.id=m.invoice_id
        WHERE m.event='deposit' AND i.subject_id=? AND i.number=?
        """,
        (contract_id, number),
    ).fetchone()
    if row is None:
        return Money.zero()
    cents = row["applied"]
    return Money(int(cents)) if isinstance(cents, int) else Money.zero()


def require_deposit_returned(
    connection: sqlite3.Connection, clock: Clock, contract_id: str
) -> None:
    """Refuse to close a contract that is still holding the owner's money.

    Ending a contract while a deposit is held leaves a liability against a
    record nobody will look at again, and the owner has to ask for the money
    back. Refusing here makes the refund part of closing the contract.
    """
    held = DepositRepository(connection, clock).held(contract_id)
    if not held.is_zero:
        raise RuleViolation(
            "refund the deposit before closing this contract",
            contract=contract_id,
            held=str(held),
        )
