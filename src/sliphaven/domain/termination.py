"""A season that ends early.

An owner who leaves in July should not pay for August. Shortening a contract
moves its end date and values the days that fall away at the monthly tariff, so
the office can see what is owed back before it raises anything. The credit is
only raised as a note when an invoice for those days has already gone out;
shortening before the month is billed needs nothing, because the invoice for it
is never issued.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.domain.deposits import require_deposit_returned
from sliphaven.domain.lifecycle import CONTRACT_TRANSITIONS, require_transition
from sliphaven.domain.pricing.contracts import berth_amount, prorated_credit
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Contract, Invoice
from sliphaven.spec.enums import ChargeKind, ContractStatus, InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.credit_notes import CreditNoteRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.suspensions import SuspensionRepository


def terminate_contract(
    connection: sqlite3.Connection, clock: Clock, contract_id: str, *, actor: str
) -> Contract:
    """Keep the last occupied day in the regular run and correct any advance bills."""
    with transaction(connection):
        contracts = ContractRepository(connection, clock)
        contract = contracts.get(contract_id)
        require_transition(
            contract.status, ContractStatus.TERMINATED, CONTRACT_TRANSITIONS, subject="contract"
        )
        require_deposit_returned(connection, clock, contract_id)
        if contract.status in (ContractStatus.DRAFT, ContractStatus.TERMINATED):
            return contracts.set_status(contract_id, ContractStatus.TERMINATED, actor=actor)

        # The departure day is used. DateRange ends at the first unused day.
        until = min(contract.period.end, clock.today() + timedelta(days=1))
        ended = contracts.set_status(
            contract_id, ContractStatus.TERMINATED, actor=actor, bill_until=until
        )
        if until < contract.period.end:
            _credit_unused_days(connection, clock, contract, until, actor)
        return ended


def _credit_unused_days(
    connection: sqlite3.Connection, clock: Clock, contract: Contract, until: date, actor: str
) -> None:
    invoices = InvoiceRepository(connection, clock)
    suspensions = SuspensionRepository(connection, clock)
    notes = CreditNoteRepository(connection, clock)
    used = DateRange(contract.period.start, max(contract.period.start, until))
    for invoice in invoices.list_for_subject("contract", contract.id):
        if invoice.status is not InvoiceStatus.ISSUED or invoice.period.end <= until:
            continue
        suspended = suspensions.suspended_days_by_contract(invoice.period).get(contract.id, 0)
        days = max(0, used.overlap_days(invoice.period) - suspended)
        # Subtract the rounded price of the stay from the actual berth charge.
        # Rounding the unused fraction separately can leave a cent behind.
        credit = Money.sum(
            line.amount - berth_amount(line.unit_amount, days, invoice.period)
            for line in invoices.lines_for(invoice.id)
            if line.kind is ChargeKind.BERTH
        )
        credit = min(credit, invoice.total - invoice.credited - invoice.written_off)
        if credit.cents > 0:
            notes.issue(
                invoice_id=invoice.id,
                amount=credit,
                reason="Unused berth days after termination",
                issued_on=clock.today(),
                actor=actor,
                unused_berth_days=True,
            )


@dataclass(frozen=True, slots=True)
class ContractShortening:
    """The contract as it now stands, the days removed, and what they were worth."""

    contract: Contract
    removed: DateRange
    credit: Money
    billed: tuple[Invoice, ...]
    dry_run: bool

    @property
    def needs_credit_note(self) -> bool:
        """True when days being given up were already invoiced."""
        return bool(self.billed) and not self.credit.is_zero


def shorten_contract(
    connection: sqlite3.Connection,
    clock: Clock,
    contract_id: str,
    new_end: date,
    *,
    actor: str,
    dry_run: bool = False,
) -> ContractShortening:
    """Bring a contract's end forward and value the days it gives up."""
    with transaction(connection):
        contracts = ContractRepository(connection, clock)
        contract = contracts.get(contract_id)
        if contract.status is ContractStatus.TERMINATED:
            raise RuleViolation(
                "a contract that has ended cannot be shortened", contract=contract_id
            )
        if new_end > contract.period.end:
            raise ValidationError(
                "a shortening has to bring the end forward",
                current=contract.period.end.isoformat(),
                given=new_end.isoformat(),
            )
        if new_end <= contract.period.start:
            raise ValidationError(
                "a contract has to keep at least one day",
                starts=contract.period.start.isoformat(),
                given=new_end.isoformat(),
            )
        if new_end == contract.period.end:
            raise ValidationError("that contract already ends then", given=new_end.isoformat())
        removed = DateRange(new_end, contract.period.end)
        plan = RatePlanRepository(connection, clock).get(contract.rate_plan_id)
        credit = prorated_credit(plan, removed)
        billed = tuple(
            invoice
            for invoice in InvoiceRepository(connection, clock).list_all(
                status=InvoiceStatus.ISSUED
            )
            if invoice.subject_kind == "contract"
            and invoice.subject_id == contract_id
            and invoice.period.overlaps(removed)
        )
        updated = contract if dry_run else contracts.extend(contract_id, new_end, actor=actor)
    return ContractShortening(
        contract=updated, removed=removed, credit=credit, billed=billed, dry_run=dry_run
    )
