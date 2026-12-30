"""The deposits that moved in a month, and the balance across it.

The office answers "what did we take in" and "what are we holding" from the same movements,
so the closing figure has to be the opening one plus what moved. These tests hold the report
to that arithmetic across every kind of movement, including a forfeit and a restoration.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.deposits import (
    forfeit_deposit,
    refund_deposit,
    restore_deposit,
    take_deposit,
)
from sliphaven.domain.reports.deposit_flow import build_deposit_flow
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from tests import factories
from tests.cli_runner import invoke_json, ok

SEASON = DateRange(date(2026, 5, 1), date(2026, 11, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_monthly_yard(connection, clock)
    contracts = []
    for agreed in ("500.00", "300.00"):
        contract = factories.make_yard_contract(
            connection, clock, stack, period=SEASON, deposit=Money.parse(agreed)
        )
        take_deposit(
            connection,
            clock,
            contract.id,
            Money.parse(agreed),
            moved_on=date(2026, 5, 2),
            actor="ops",
        )
        contracts.append(contract)
    return connection, clock, contracts


def test_the_month_counts_every_movement_of_the_deposit(yard) -> None:
    connection, clock, contracts = yard
    refund_deposit(
        connection,
        clock,
        contracts[0].id,
        Money.parse("500.00"),
        moved_on=date(2026, 6, 4),
        actor="ops",
    )
    forfeit_deposit(
        connection,
        clock,
        contracts[1].id,
        Money.parse("80.00"),
        reason="broken cleat",
        moved_on=date(2026, 6, 9),
        actor="ops",
    )
    found = build_deposit_flow(connection, month_bounds(2026, 6))
    assert found.count == 2
    assert found.by_kind["refunded"] == Money.parse("500.00")
    assert found.by_kind["forfeited"] == Money.parse("80.00")
    assert found.by_kind["received"] == Money.zero()


def test_the_closing_balance_is_the_opening_one_plus_what_moved(yard) -> None:
    connection, clock, contracts = yard
    refund_deposit(
        connection,
        clock,
        contracts[0].id,
        Money.parse("200.00"),
        moved_on=date(2026, 6, 4),
        actor="ops",
    )
    june = build_deposit_flow(connection, month_bounds(2026, 6))
    assert june.opening == Money.parse("800.00")
    assert june.net == Money(-20000)
    assert june.closing == Money.parse("600.00")
    assert june.reconciles()


def test_a_restoration_is_money_held_again(yard) -> None:
    connection, clock, contracts = yard
    forfeit_deposit(
        connection,
        clock,
        contracts[1].id,
        Money.parse("80.00"),
        reason="broken cleat",
        moved_on=date(2026, 6, 9),
        actor="ops",
    )
    restore_deposit(
        connection,
        clock,
        contracts[1].id,
        Money.parse("80.00"),
        reason="cleat was worn, not broken",
        moved_on=date(2026, 6, 20),
        actor="ops",
    )
    june = build_deposit_flow(connection, month_bounds(2026, 6))
    assert june.by_kind["forfeited"] == Money.parse("80.00")
    assert june.by_kind["restored"] == Money.parse("80.00")
    assert june.net == Money.zero()
    assert june.closing == june.opening
    assert june.reconciles()


def test_a_quiet_month_still_reconciles(yard) -> None:
    connection, _clock, _contracts = yard
    quiet = build_deposit_flow(connection, month_bounds(2026, 7))
    assert quiet.count == 0
    assert quiet.net.is_zero
    assert quiet.closing == quiet.opening
    assert quiet.reconciles()


def test_the_command_prints_the_reconciliation(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import live_contract

    db = cli_yard["db"]
    contract_id = live_contract(db, cli_yard, deposit="400.00")  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract_id, "--amount", "400.00", "--on", "2026-05-03"],
        db=db,
    )
    payload = invoke_json(["report", "deposit-flow", "--month", "2026-05"], db=db)[1]
    assert payload["by_kind_cents"]["received"] == 40000
    assert payload["opening_cents"] == 0
    assert payload["closing_cents"] == 40000
    assert payload["reconciles"] is True
    body = ok(["report", "deposit-flow", "--month", "2026-05"], db=db)
    assert "closing 400.00" in body
    assert "reconcile" in body


def test_the_window_can_be_read_per_owner(yard) -> None:
    """Whose deposit moved, and where each holding ended up."""
    from sliphaven.domain.reports.deposit_flow import deposit_flow_by_owner

    connection, clock, contracts = yard
    refund_deposit(
        connection,
        clock,
        contracts[0].id,
        Money.parse("200.00"),
        moved_on=date(2026, 6, 4),
        actor="ops",
    )
    rows = deposit_flow_by_owner(connection, month_bounds(2026, 6))
    assert len(rows) == 1
    assert rows[0].by_kind == {"refunded": Money.parse("200.00")}
    assert rows[0].net == Money(-20000)


def test_the_deposit_movements_can_be_read_month_by_month(yard) -> None:
    """The closing column is money the marina has to give back."""
    from sliphaven.domain.reports.deposit_flow import deposit_flow_series

    connection, clock, contracts = yard
    refund_deposit(
        connection,
        clock,
        contracts[0].id,
        Money.parse("200.00"),
        moved_on=date(2026, 6, 4),
        actor="ops",
    )
    series = deposit_flow_series(connection, months=3, ending=month_bounds(2026, 6))
    labels = [label for label, _found in series]
    assert labels == ["2026-04", "2026-05", "2026-06"]
    june = dict(series)["2026-06"]
    assert june.by_kind["refunded"] == Money.parse("200.00")
    assert june.closing == Money.parse("600.00")
    assert june.reconciles()
