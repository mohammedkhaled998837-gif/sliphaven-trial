"""Putting a kept deposit back when the forfeit was wrong.

A forfeit is a judgement, and a judgement needs a way back that is not a cash refund. The
restoration lowers revenue and raises the liability again, so the money is the owner's
without the marina paying out what it never owed. The tests hold it to the arithmetic, to
the ceiling of what was actually kept, and to the reason being on the record.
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
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.deposits import DepositRepository
from tests import factories
from tests.cli_runner import invoke_json, ok

PERIOD = DateRange(date(2026, 5, 1), date(2026, 11, 1))


@pytest.fixture()
def kept_contract(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(
        connection, clock, stack, period=PERIOD, deposit=Money.parse("500.00")
    )
    take_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("500.00"),
        moved_on=date(2026, 5, 1),
        actor="ops",
    )
    forfeit_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("120.00"),
        reason="broken cleat",
        moved_on=date(2026, 10, 2),
        actor="ops",
    )
    return connection, clock, contract


def _totals(connection: sqlite3.Connection) -> dict[str, int]:
    return {
        row["account"]: row["net"]
        for row in connection.execute(
            "SELECT account, sum(debit_cents) - sum(credit_cents) AS net "
            "FROM ledger_entries GROUP BY account"
        )
    }


def test_a_restoration_puts_the_money_back_on_the_liability(kept_contract) -> None:
    connection, clock, contract = kept_contract
    held = restore_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("120.00"),
        reason="cleat was worn, not broken",
        moved_on=date(2026, 10, 9),
        actor="ops",
    )
    assert held == Money.parse("500.00")
    totals = _totals(connection)
    assert totals["customer_deposits"] == -50000
    assert "other_revenue" not in totals or totals["other_revenue"] == 0
    assert sum(totals.values()) == 0


def test_more_than_was_kept_cannot_be_restored(kept_contract) -> None:
    connection, clock, contract = kept_contract
    with pytest.raises(RuleViolation) as caught:
        restore_deposit(
            connection,
            clock,
            contract.id,
            Money.parse("200.00"),
            reason="the whole cleat was fine",
            moved_on=date(2026, 10, 9),
            actor="ops",
        )
    assert caught.value.details["kept"] == "120.00"


def test_a_second_restoration_cannot_reuse_the_same_money(kept_contract) -> None:
    connection, clock, contract = kept_contract
    restore_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("100.00"),
        reason="cleat was worn, not broken",
        moved_on=date(2026, 10, 9),
        actor="ops",
    )
    with pytest.raises(RuleViolation):
        restore_deposit(
            connection,
            clock,
            contract.id,
            Money.parse("100.00"),
            reason="second look at the same cleat",
            moved_on=date(2026, 10, 10),
            actor="ops",
        )
    assert DepositRepository(connection, clock).forfeited_net(contract.id) == Money.parse("20.00")


def test_a_restoration_needs_a_reason(kept_contract) -> None:
    connection, clock, contract = kept_contract
    with pytest.raises(ValidationError):
        restore_deposit(
            connection,
            clock,
            contract.id,
            Money.parse("50.00"),
            reason="nope",
            moved_on=date(2026, 10, 9),
            actor="ops",
        )


def test_the_history_reads_forfeit_then_restored(kept_contract) -> None:
    connection, clock, contract = kept_contract
    restore_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("20.00"),
        reason="cleat was worn, not broken",
        moved_on=date(2026, 10, 9),
        actor="ops",
    )
    movements = DepositRepository(connection, clock).movements(contract.id)
    assert [movement.kind for movement in movements] == [
        "received",
        "forfeited",
        "restored",
    ]
    assert movements[-1].signed == Money.parse("20.00")
    assert movements[-1].reason == "cleat was worn, not broken"


def test_the_command_reports_the_money_held_again(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import live_contract

    db = cli_yard["db"]
    contract_id = live_contract(db, cli_yard, deposit="500.00")  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract_id, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,
    )
    ok(
        [
            "contract",
            "deposit",
            "forfeit",
            contract_id,
            "--amount",
            "90.00",
            "--reason",
            "broken cleat at C4",
            "--on",
            "2026-06-10",
        ],
        db=db,
    )
    payload = invoke_json(
        [
            "contract",
            "deposit",
            "restore",
            contract_id,
            "--amount",
            "90.00",
            "--reason",
            "cleat was worn, not broken",
            "--on",
            "2026-06-12",
        ],
        db=db,
    )[1]
    assert payload["restored_cents"] == 9000
    assert payload["held_cents"] == 50000
    body = ok(["contract", "deposit", "show", contract_id], db=db)
    assert "restored" in body


def test_a_refunded_deposit_leaves_nothing_to_restore(kept_contract) -> None:
    connection, clock, contract = kept_contract
    refund_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("380.00"),
        moved_on=date(2026, 10, 9),
        actor="ops",
    )
    held = restore_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("120.00"),
        reason="cleat was worn, not broken",
        moved_on=date(2026, 10, 10),
        actor="ops",
    )
    assert held == Money.parse("120.00")
