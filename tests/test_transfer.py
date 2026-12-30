"""A boat sold mid-season takes its berth with it; its debts stay behind."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.transfer import transfer_contract
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import ContractStatus, RateUnit
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.vessels import VesselRepository
from tests import factories

PERIOD = DateRange(date(2026, 5, 1), date(2026, 11, 1))


@pytest.fixture()
def sale(connection: sqlite3.Connection, clock: FixedClock):
    """An active contract and a second owner who could buy the boat."""
    stack = factories.make_yard(
        connection,
        clock,
        plan_code="MED-SUMMER-MONTH",
        plan_unit=RateUnit.MONTH,
        plan_amount="1240.00",
    )
    contract = factories.make_yard_contract(
        connection,
        clock,
        stack,
        period=PERIOD,
    )
    buyer = OwnerRepository(connection, clock).create(name="D. Whitlock", actor="ops")
    return connection, clock, contract, buyer


def test_a_sold_boat_keeps_its_berth_and_running_contract(sale):
    connection, clock, contract, buyer = sale
    moved = transfer_contract(connection, clock, contract.id, buyer.id, actor="ops")
    assert moved.owner_id == buyer.id
    assert (moved.berth_id, moved.status) == (contract.berth_id, ContractStatus.ACTIVE)
    assert VesselRepository(connection, clock).get(moved.vessel_id).owner_id == buyer.id


def test_the_audit_trail_names_both_sides_of_the_sale(sale):
    connection, clock, contract, buyer = sale
    transfer_contract(connection, clock, contract.id, buyer.id, actor="ops")
    rows = connection.execute(
        "SELECT action, detail FROM audit_events WHERE action LIKE '%transfer' ORDER BY rowid"
    ).fetchall()
    assert [row["action"] for row in rows] == ["vessel.transfer", "contract.transfer"]
    assert contract.owner_id in rows[1]["detail"] and buyer.id in rows[1]["detail"]


def test_a_seller_with_an_unpaid_invoice_cannot_hand_the_boat_over(sale):
    connection, clock, contract, buyer = sale
    bill_contracts(connection, clock, period=PERIOD, actor="ops")
    with pytest.raises(RuleViolation) as caught:
        transfer_contract(connection, clock, contract.id, buyer.id, actor="ops")
    assert "invoices" in caught.value.details
    assert "outstanding" in caught.value.details
    assert ContractRepository(connection, clock).get(contract.id).owner_id == contract.owner_id


def test_a_draft_contract_is_not_a_sale(sale):
    connection, clock, contract, buyer = sale
    draft = ContractRepository(connection, clock).create(
        owner_id=contract.owner_id,
        vessel_id=contract.vessel_id,
        berth_id=contract.berth_id,
        season=contract.season,
        period=PERIOD,
        rate_plan_id=contract.rate_plan_id,
        deposit=Money.zero(),
        actor="ops",
    )
    with pytest.raises(RuleViolation):
        transfer_contract(connection, clock, draft.id, buyer.id, actor="ops")


def test_the_same_owner_twice_is_refused(sale):
    connection, clock, contract, _ = sale
    with pytest.raises(ValidationError):
        transfer_contract(connection, clock, contract.id, contract.owner_id, actor="ops")


def test_a_written_off_invoice_does_not_stop_a_contract_changing_hands(sale):
    """The debt was given up, so the buyer does not inherit it."""
    connection, clock, contract, buyer = sale
    from sliphaven.store.repositories.invoices import InvoiceRepository

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    InvoiceRepository(connection, clock).write_off(
        run.created[0].invoice_id or "",
        Money.parse("1240.00"),
        reason="Owner gone",
        written_on=date(2026, 8, 1),
        actor="ops",
    )
    moved = transfer_contract(connection, clock, contract.id, buyer.id, actor="ops")
    assert moved.owner_id == buyer.id
