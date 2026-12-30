"""The monthly billing run over active contracts.

The run is idempotent: the invoice table's unique key on (subject, period)
means running May twice bills May once, and the second run reports the invoice
it found instead of writing a duplicate. A dry run prices everything and writes
nothing, which is what an operator wants before the first real run.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.posting import post_invoice
from sliphaven.domain.pricing.contracts import bill_contract_month
from sliphaven.domain.pricing.power import PowerBill, bill_power
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Contract, PowerTier
from sliphaven.spec.enums import ContractStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.suspensions import SuspensionRepository
from sliphaven.store.repositories.water import WaterReadingRepository


@dataclass(frozen=True, slots=True)
class BillingOutcome:
    subject_kind: str
    subject_id: str
    invoice_id: str | None
    invoice_number: str | None
    line_count: int
    total: Money
    skipped: str | None


@dataclass(frozen=True, slots=True)
class BillingRun:
    period: DateRange
    outcomes: tuple[BillingOutcome, ...]

    @property
    def created(self) -> tuple[BillingOutcome, ...]:
        """Outcomes this run invoiced for the first time."""
        return tuple(
            outcome
            for outcome in self.outcomes
            if outcome.invoice_id is not None and outcome.skipped is None
        )

    @property
    def already_invoiced(self) -> tuple[BillingOutcome, ...]:
        return tuple(outcome for outcome in self.outcomes if outcome.skipped == "already_invoiced")

    @property
    def priced(self) -> tuple[BillingOutcome, ...]:
        """Dry-run outcomes: priced, but nothing was written."""
        return tuple(outcome for outcome in self.outcomes if outcome.skipped == "dry_run")

    @property
    def skipped(self) -> tuple[BillingOutcome, ...]:
        return tuple(outcome for outcome in self.outcomes if outcome.invoice_id is None)

    @property
    def total(self) -> Money:
        """What the period comes to, whether this run wrote it or found it."""
        return Money.sum(outcome.total for outcome in self.outcomes)

    @property
    def new_total(self) -> Money:
        """What this run actually put on the books."""
        return Money.sum(outcome.total for outcome in (*self.created, *self.priced))


def bill_contracts(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    period: DateRange,
    actor: str,
    dry_run: bool = False,
) -> BillingRun:
    """Invoice every active contract that overlaps ``period``."""
    if period.days < 1:
        raise ValidationError("a billing period needs at least one day", given=str(period))
    contracts = [
        contract
        for contract in ContractRepository(connection, clock).list_all()
        if contract.status in (ContractStatus.ACTIVE, ContractStatus.SUSPENDED)
    ]
    due = [contract for contract in contracts if contract.period.overlaps(period)]
    if not due:
        return BillingRun(period=period, outcomes=())
    with transaction(connection):
        outcomes = _bill_each(connection, clock, due, period, actor, dry_run)
    return BillingRun(period=period, outcomes=tuple(outcomes))


def _bill_each(
    connection: sqlite3.Connection,
    clock: Clock,
    contracts: list[Contract],
    period: DateRange,
    actor: str,
    dry_run: bool,
) -> list[BillingOutcome]:
    berths = {
        berth.id: berth
        for berth in BerthRepository(connection, clock).list_by_ids(
            sorted({contract.berth_id for contract in contracts})
        )
    }
    plan_ids = sorted({contract.rate_plan_id for contract in contracts})
    plans = {plan.id: plan for plan in RatePlanRepository(connection, clock).list_by_ids(plan_ids)}
    tiers = RatePlanRepository(connection, clock).tiers_for_many(plan_ids)
    suspended = SuspensionRepository(connection, clock).suspended_days_by_contract(period)
    metered = MeterRepository(connection, clock).totals_for_period(
        subject_kind="contract", period=period
    )
    water = WaterReadingRepository(connection, clock).totals_for_period(
        subject_kind="contract", period=period
    )
    invoices = InvoiceRepository(connection, clock)
    ledger = LedgerRepository(connection, clock)
    outcomes: list[BillingOutcome] = []
    for contract in contracts:
        plan = plans.get(contract.rate_plan_id)
        berth = berths.get(contract.berth_id)
        if plan is None or berth is None:
            raise ValidationError(
                "a contract points at a rate plan or berth that is gone",
                contract=contract.id,
            )
        power = _power_for(contract, plan.power_included_kwh_milli, tiers, metered)
        lines = bill_contract_month(
            contract,
            plan,
            berth,
            period,
            suspended_days=suspended.get(contract.id, 0),
            power=power,
            water_litres=water.get(contract.id, 0),
        )
        outcomes.append(
            _record(
                contract,
                period,
                lines,
                invoices,
                ledger,
                actor,
                dry_run,
                skip_when_empty="no_billable_days",
            )
        )
    return outcomes


def _power_for(
    contract: Contract,
    included_kwh_milli: int,
    tiers: dict[str, list[PowerTier]],
    metered: dict[str, int],
) -> PowerBill | None:
    consumed = metered.get(contract.id, 0)
    plan_tiers = tiers.get(contract.rate_plan_id, [])
    if consumed == 0 or not plan_tiers:
        return None
    return bill_power(consumed, plan_tiers, included_kwh_milli=included_kwh_milli)


def _record(
    contract: Contract,
    period: DateRange,
    lines: list[ChargeLine],
    invoices: InvoiceRepository,
    ledger: LedgerRepository,
    actor: str,
    dry_run: bool,
    *,
    skip_when_empty: str,
) -> BillingOutcome:
    total = Money.sum(line.amount for line in lines)
    if not lines or total.is_zero:
        return BillingOutcome(
            subject_kind="contract",
            subject_id=contract.id,
            invoice_id=None,
            invoice_number=None,
            line_count=0,
            total=Money.zero(),
            skipped=skip_when_empty,
        )
    existing = invoices.find("contract", contract.id, period.start)
    if existing is not None:
        return BillingOutcome(
            subject_kind="contract",
            subject_id=contract.id,
            invoice_id=existing.id,
            invoice_number=existing.number,
            line_count=len(lines),
            total=existing.total,
            skipped="already_invoiced",
        )
    if dry_run:
        return BillingOutcome(
            subject_kind="contract",
            subject_id=contract.id,
            invoice_id=None,
            invoice_number=None,
            line_count=len(lines),
            total=total,
            skipped="dry_run",
        )
    invoice = invoices.create(
        subject_kind="contract",
        subject_id=contract.id,
        period=period,
        lines=lines,
        issue=True,
        actor=actor,
    )
    post_invoice(ledger, invoice_number=invoice.number, lines=lines)
    return BillingOutcome(
        subject_kind="contract",
        subject_id=contract.id,
        invoice_id=invoice.id,
        invoice_number=invoice.number,
        line_count=len(lines),
        total=invoice.total,
        skipped=None,
    )
