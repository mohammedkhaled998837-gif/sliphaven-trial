"""Closing a contract: square the account, refund the deposit, end it."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.closing import close_contract
from sliphaven.domain.deposits import take_deposit
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.errors import RuleViolation
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.enums import ChargeKind, ContractStatus
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.deposits import DepositRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def contract_with_deposit(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(
        connection,
        clock,
        stack,
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
        deposit=Money.parse("500.00"),
    )
    take_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("500.00"),
        moved_on=date(2026, 5, 1),
        actor="ops",
    )
    return connection, clock, contract


def test_closing_refunds_the_deposit_and_ends_the_contract(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    closed = close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    assert closed.refunded == Money.parse("500.00")
    assert closed.contract.status is ContractStatus.TERMINATED
    assert DepositRepository(connection, clock).held(contract.id).is_zero


def test_a_contract_that_owes_money_is_not_closed(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    bill_contracts(connection, clock, period=MAY, actor="ops")
    with pytest.raises(RuleViolation) as caught:
        close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    assert "invoices" in caught.value.details
    live = ContractRepository(connection, clock).get(contract.id)
    assert live.status is ContractStatus.ACTIVE
    assert DepositRepository(connection, clock).held(contract.id) == Money.parse("500.00")


def test_closing_twice_is_refused(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    with pytest.raises(RuleViolation):
        close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")


def test_a_contract_without_a_deposit_closes_cleanly(
    connection: sqlite3.Connection, clock: FixedClock
):
    marina = factories.make_marina(connection, clock)
    dock = factories.make_dock(connection, clock, marina)
    berth = factories.make_berth(connection, clock, dock)
    owner = factories.make_owner(connection, clock)
    vessel = factories.make_vessel(connection, clock, owner)
    plan = factories.make_plan(connection, clock, code="MED-MONTH")
    contract = factories.make_contract(
        connection, clock, owner=owner, vessel=vessel, berth=berth, plan=plan
    )
    closed = close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    assert closed.refunded.is_zero
    assert closed.contract.status is ContractStatus.TERMINATED


def test_the_berth_is_free_after_closing(contract_with_deposit):
    """Closing early frees the days that follow and leaves the days that were used."""
    from sliphaven.store.repositories.occupancy import OccupancyRepository

    connection, clock, contract = contract_with_deposit
    occupancy = OccupancyRepository(connection, clock)
    before = occupancy.windows(MAY)
    close_contract(connection, clock, contract.id, on=date(2026, 8, 10), actor="ops")
    assert occupancy.windows(MAY)[0].status == before[0].status == "active"
    august = occupancy.windows(DateRange(date(2026, 8, 1), date(2026, 9, 1)))
    assert [window.period.end for window in august] == [date(2026, 8, 11)]
    assert occupancy.windows(DateRange(date(2026, 9, 1), date(2026, 10, 1))) == []


def test_a_month_nobody_billed_can_still_be_billed_after_closing(contract_with_deposit):
    """The days used before closing are owed; the days after it are not."""
    connection, clock, contract = contract_with_deposit
    close_contract(connection, clock, contract.id, on=date(2026, 8, 10), actor="ops")
    repository = ContractRepository(connection, clock)
    july = DateRange(date(2026, 7, 1), date(2026, 8, 1))
    assert [item.id for item in repository.for_billing(july)] == [contract.id]
    assert repository.for_billing(DateRange(date(2026, 9, 1), date(2026, 10, 1))) == []


def test_a_closed_draft_never_used_its_berth(contract_with_deposit):
    from sliphaven.store.repositories.occupancy import OccupancyRepository

    connection, clock, contract = contract_with_deposit
    connection.execute("UPDATE contracts SET status='draft' WHERE id=?", (contract.id,))
    close_contract(connection, clock, contract.id, on=date(2026, 8, 10), actor="ops")
    assert OccupancyRepository(connection, clock).windows(MAY) == []


def _draft_invoice(connection: sqlite3.Connection, clock: FixedClock, contract_id: str):
    return InvoiceRepository(connection, clock).create(
        subject_kind="contract",
        subject_id=contract_id,
        period=MAY,
        lines=[
            ChargeLine(
                kind=ChargeKind.BERTH,
                description="Berth, May",
                quantity_milli=1000,
                unit_amount=Money.parse("1240.00"),
            )
        ],
        issue=False,
        actor="ops",
    )


def test_a_draft_invoice_holds_the_contract_open(contract_with_deposit) -> None:
    """A bill that can still be issued would otherwise land on a closed contract."""
    connection, clock, contract = contract_with_deposit
    draft = _draft_invoice(connection, clock, contract.id)
    with pytest.raises(RuleViolation) as caught:
        close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    assert "draft" in caught.value.message
    assert draft.number in str(caught.value.details.get("invoices", ""))
    assert ContractRepository(connection, clock).get(contract.id).status is ContractStatus.ACTIVE


def test_money_held_for_the_owner_holds_the_contract_open(contract_with_deposit) -> None:
    """A credit balance is the marina's debt; closing must not swallow it."""
    connection, clock, contract = contract_with_deposit
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    connection.execute(
        "UPDATE invoices SET paid_cents = ? WHERE id = ?",
        (invoice.total.cents + 5000, invoice_id),
    )
    with pytest.raises(RuleViolation) as caught:
        close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    assert "owed" in caught.value.message
    assert caught.value.details.get("owed_cents") == 5000


def test_closing_says_what_the_berth_account_came_to(contract_with_deposit):
    """The office is about to hand money back, so it sees the arithmetic it signed off."""
    connection, clock, contract = contract_with_deposit
    billed = bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 6, 1)), actor="ops"
    )
    invoice_id = billed.created[0].invoice_id or ""
    from sliphaven.store.repositories.payments import PaymentRepository

    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("1240.00"),
        method="cash",
        received_on=date(2026, 5, 2),
        reference=None,
        actor="ops",
    )
    closed = close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    assert closed.invoices == 1
    assert closed.billed == Money.parse("1240.00")
    assert closed.settled == Money.parse("1240.00")
    assert closed.final_balance.is_zero
    assert closed.refunded == Money.parse("500.00")


def test_a_dry_run_reports_the_same_figures_and_writes_nothing(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    preview = close_contract(
        connection, clock, contract.id, on=date(2026, 11, 1), actor="ops", dry_run=True
    )
    assert preview.refunded == Money.parse("500.00")
    assert ContractRepository(connection, clock).get(contract.id).status is ContractStatus.ACTIVE
    assert DepositRepository(connection, clock).held(contract.id) == Money.parse("500.00")
    closed = close_contract(connection, clock, contract.id, on=date(2026, 11, 1), actor="ops")
    assert closed.refunded == preview.refunded
    assert closed.final_balance == preview.final_balance
