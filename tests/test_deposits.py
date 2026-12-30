"""Deposits are a liability the marina holds, not income."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.deposits import (
    refund_deposit,
    require_deposit_returned,
    take_deposit,
)
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.observability.metrics import collect_metrics
from sliphaven.periods import DateRange
from sliphaven.store.repositories.deposits import DepositRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.owners import OwnerRepository
from tests import factories

PERIOD = DateRange(date(2026, 5, 1), date(2026, 11, 1))


def _take(connection, clock, contract, amount: str, on: date = date(2026, 5, 1)):  # type: ignore[no-untyped-def]
    return take_deposit(
        connection, clock, contract.id, Money.parse(amount), moved_on=on, actor="ops"
    )


def _refund(connection, clock, contract, amount: str, on: date = date(2026, 11, 1)):  # type: ignore[no-untyped-def]
    return refund_deposit(
        connection, clock, contract.id, Money.parse(amount), moved_on=on, actor="ops"
    )


@pytest.fixture()
def contract_with_deposit(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(
        connection,
        clock,
        stack,
        period=PERIOD,
        deposit=Money.parse("500.00"),
    )
    return connection, clock, contract


def test_a_deposit_taken_is_cash_in_and_a_liability(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    held = _take(connection, clock, contract, "500.00")
    assert held == Money.parse("500.00")
    totals = {
        row["account"]: row["net"]
        for row in connection.execute(
            "SELECT account, sum(debit_cents) - sum(credit_cents) AS net "
            "FROM ledger_entries GROUP BY account"
        )
    }
    assert totals == {"cash": 50000, "customer_deposits": -50000}


def test_more_than_the_agreed_deposit_is_refused(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    with pytest.raises(RuleViolation) as caught:
        _take(connection, clock, contract, "600.00")
    assert caught.value.details["agreed"] == "500.00"
    assert DepositRepository(connection, clock).held(contract.id).is_zero


def test_a_refund_gives_the_money_back_and_clears_the_liability(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    _take(connection, clock, contract, "500.00")
    held = _refund(connection, clock, contract, "500.00")
    assert held.is_zero
    totals = {
        row["account"]: row["net"]
        for row in connection.execute(
            "SELECT account, sum(debit_cents) - sum(credit_cents) AS net "
            "FROM ledger_entries GROUP BY account"
        )
    }
    assert totals == {"cash": 0, "customer_deposits": 0}


def test_a_partial_refund_leaves_the_rest_held(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    _take(connection, clock, contract, "500.00")
    held = _refund(connection, clock, contract, "200.00", on=date(2026, 6, 1))
    assert held == Money.parse("300.00")
    assert len(DepositRepository(connection, clock).movements(contract.id)) == 2


def test_refunding_more_than_is_held_is_refused(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    _take(connection, clock, contract, "100.00")
    with pytest.raises(RuleViolation) as caught:
        _refund(connection, clock, contract, "150.00", on=date(2026, 6, 1))
    assert caught.value.details["held"] == "100.00"


@pytest.mark.parametrize("amount", ["0.00", "-5.00"])
def test_a_movement_has_to_be_positive(contract_with_deposit, amount: str):
    connection, clock, contract = contract_with_deposit
    with pytest.raises(ValidationError):
        take_deposit(
            connection,
            clock,
            contract.id,
            Money.parse(amount),
            moved_on=date(2026, 5, 1),
            actor="ops",
        )


def test_every_movement_balances(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    _take(connection, clock, contract, "500.00")
    _refund(connection, clock, contract, "500.00")
    unbalanced = connection.execute(
        "SELECT group_id FROM ledger_entries GROUP BY group_id "
        "HAVING sum(debit_cents) <> sum(credit_cents)"
    ).fetchall()
    assert unbalanced == []


def test_a_contract_holding_a_deposit_cannot_be_closed(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    _take(connection, clock, contract, "500.00")
    with pytest.raises(RuleViolation) as caught:
        require_deposit_returned(connection, clock, contract.id)
    assert caught.value.details["held"] == "500.00"
    _refund(connection, clock, contract, "500.00")
    require_deposit_returned(connection, clock, contract.id)


def test_the_held_report_lists_only_contracts_holding_money(contract_with_deposit):
    from sliphaven.domain.reports.deposits import deposits_held

    connection, clock, contract = contract_with_deposit
    assert deposits_held(connection) == []
    _take(connection, clock, contract, "500.00")
    held = deposits_held(connection)
    assert [(row.contract_id, row.held) for row in held] == [(contract.id, Money.parse("500.00"))]
    owner = OwnerRepository(connection, clock).get(contract.owner_id)
    assert held[0].owner_name == owner.name
    assert held[0].berth_code == "A1"
    _refund(connection, clock, contract, "500.00")
    assert deposits_held(connection) == []


def test_the_summary_and_the_metrics_both_show_the_held_deposit(contract_with_deposit):
    connection, clock, contract = contract_with_deposit
    _take(connection, clock, contract, "500.00")
    balances = LedgerRepository(connection, clock).trial_balance()
    assert balances["customer_deposits"] == -50000
    samples = {
        sample.name: sample.value for sample in collect_metrics(connection, today=clock.today())
    }
    assert samples["deposits_held_cents"] == 50000
