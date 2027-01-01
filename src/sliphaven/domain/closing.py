"""Closing a contract at the end of the season.

Ending a contract is not one write. The owner gets their deposit back, the berth
is released, and the account has to be square first. Doing that as three
commands leaves room to do two of them and forget the third, so closing is one
command in one transaction: refuse while money is owed, refund what is held, then
end the contract.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.domain.deposits import refund_deposit
from sliphaven.domain.lifecycle import CONTRACT_TRANSITIONS, require_transition
from sliphaven.errors import RuleViolation
from sliphaven.money import Money
from sliphaven.spec.entities import Contract, Invoice
from sliphaven.spec.enums import ContractStatus, InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.deposits import DepositRepository
from sliphaven.store.repositories.invoices import InvoiceRepository


@dataclass(frozen=True, slots=True)
class ClosedContract:
    """What closing a contract did, and what the berth's account came to."""

    contract: Contract
    refunded: Money
    billed: Money = field(default_factory=Money.zero)
    settled: Money = field(default_factory=Money.zero)
    credited: Money = field(default_factory=Money.zero)
    written_off: Money = field(default_factory=Money.zero)
    invoices: int = 0

    @property
    def final_balance(self) -> Money:
        """What the account came to: nothing, or closing would have been refused."""
        return self.billed - self.settled - self.credited - self.written_off


def _refuse_an_unsettled_account(invoices: list[Invoice], contract_id: str) -> None:
    """Refuse to close while the berth's account is anything but square.

    Three ways it is not: money still owed to the marina, money the marina owes back, and a
    draft bill that could still be issued against a contract nobody will look at again.
    """
    owing = [
        invoice
        for invoice in invoices
        if invoice.status is InvoiceStatus.ISSUED and invoice.outstanding.cents > 0
    ]
    if owing:
        raise RuleViolation(
            "settle the invoices before closing the contract",
            contract=contract_id,
            invoices=", ".join(invoice.number for invoice in owing),
        )
    owed = [
        invoice
        for invoice in invoices
        if invoice.status is InvoiceStatus.ISSUED and invoice.outstanding.cents < 0
    ]
    if owed:
        raise RuleViolation(
            "the owner is owed money on these invoices; refund it before closing",
            contract=contract_id,
            invoices=", ".join(invoice.number for invoice in owed),
            owed_cents=sum(-invoice.outstanding.cents for invoice in owed),
        )
    drafts = [invoice for invoice in invoices if invoice.status is InvoiceStatus.DRAFT]
    if drafts:
        raise RuleViolation(
            "issue or void the draft invoices before closing the contract",
            contract=contract_id,
            invoices=", ".join(invoice.number for invoice in drafts),
        )


def close_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    *,
    on: date,
    actor: str,
    dry_run: bool = False,
) -> ClosedContract:
    """Settle a contract: refuse if it owes money, refund the deposit, end it.

    ``dry_run`` runs the same checks and reports what closing would refund and what the
    account came to, without writing anything: the office asks before it commits, and the
    answer has to be the one the real close would give.
    """
    with transaction(connection):
        contracts = ContractRepository(connection, clock)
        contract = contracts.get(contract_id)
        require_transition(
            contract.status, ContractStatus.TERMINATED, CONTRACT_TRANSITIONS, subject="contract"
        )
        if contract.status is ContractStatus.TERMINATED:
            raise RuleViolation("that contract is already closed", contract=contract_id)
        invoices = InvoiceRepository(connection, clock).list_for_subject("contract", contract_id)
        _refuse_an_unsettled_account(invoices, contract_id)
        held = DepositRepository(connection, clock).held(contract_id)
        summary = ClosedContract(
            contract=contract,
            refunded=held,
            billed=Money.sum(invoice.total for invoice in invoices),
            settled=Money.sum(invoice.paid for invoice in invoices),
            credited=Money.sum(invoice.credited for invoice in invoices),
            written_off=Money.sum(invoice.written_off for invoice in invoices),
            invoices=len(invoices),
        )
        if dry_run:
            return summary
        if not held.is_zero:
            refund_deposit(connection, clock, contract_id, held, moved_on=on, actor=actor)
        # The closing day is used. A draft never used its berth.
        used = contract.status is not ContractStatus.DRAFT
        ended = contracts.set_status(
            contract_id,
            ContractStatus.TERMINATED,
            actor=actor,
            bill_until=min(contract.period.end, on + timedelta(days=1)) if used else None,
        )
    return ClosedContract(
        contract=ended,
        refunded=summary.refunded,
        billed=summary.billed,
        settled=summary.settled,
        credited=summary.credited,
        written_off=summary.written_off,
        invoices=summary.invoices,
    )
