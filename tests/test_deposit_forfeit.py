"""Keeping part of a deposit, and saying why.

A forfeit is the third movement a deposit can have: the money stays in the marina, the
liability falls and revenue rises by the same amount, and the owner is told what it was
kept for. The tests hold it to the arithmetic, to the ceiling of what is actually held,
and to the reason being on the record.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.deposits import forfeit_deposit, take_deposit
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.deposits import DepositRepository
from tests import factories
from tests.cli_runner import invoke_json, ok

PERIOD = DateRange(date(2026, 5, 1), date(2026, 11, 1))


@pytest.fixture()
def held_contract(connection: sqlite3.Connection, clock: FixedClock):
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
    return connection, clock, contract


def _totals(connection: sqlite3.Connection) -> dict[str, int]:
    return {
        row["account"]: row["net"]
        for row in connection.execute(
            "SELECT account, sum(debit_cents) - sum(credit_cents) AS net "
            "FROM ledger_entries GROUP BY account"
        )
    }


def test_a_forfeit_turns_held_money_into_revenue(held_contract) -> None:
    connection, clock, contract = held_contract
    held = forfeit_deposit(
        connection,
        clock,
        contract.id,
        Money.parse("120.00"),
        reason="broken cleat at C4",
        moved_on=date(2026, 11, 2),
        actor="ops",
    )
    assert held == Money.parse("380.00")
    totals = _totals(connection)
    assert totals["customer_deposits"] == -38000
    assert totals["other_revenue"] == -12000
    assert totals["cash"] == 50000
    assert sum(totals.values()) == 0


def test_a_forfeit_above_what_is_held_is_refused(held_contract) -> None:
    connection, clock, contract = held_contract
    with pytest.raises(RuleViolation) as caught:
        forfeit_deposit(
            connection,
            clock,
            contract.id,
            Money.parse("600.00"),
            reason="repairs after the season",
            moved_on=date(2026, 11, 2),
            actor="ops",
        )
    assert caught.value.details["held"] == "500.00"
    assert DepositRepository(connection, clock).held(contract.id) == Money.parse("500.00")


def test_a_forfeit_without_a_usable_reason_is_refused(held_contract) -> None:
    connection, clock, contract = held_contract
    with pytest.raises(ValidationError):
        forfeit_deposit(
            connection,
            clock,
            contract.id,
            Money.parse("50.00"),
            reason="  oops ",
            moved_on=date(2026, 11, 2),
            actor="ops",
        )
    with pytest.raises(ValidationError):
        forfeit_deposit(
            connection,
            clock,
            contract.id,
            Money.parse("0.00"),
            reason="lost keys at the gate",
            moved_on=date(2026, 11, 2),
            actor="ops",
        )


def test_the_database_refuses_a_forfeit_with_no_reason(held_contract) -> None:
    connection, _clock, contract = held_contract
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO deposits (id, contract_id, kind, amount_cents, reason, moved_on,"
            " created_at) VALUES ('dep_x', ?, 'forfeited', 1000, NULL, '2026-11-02',"
            " '2026-11-02T09:00:00+00:00')",
            (contract.id,),
        )


def test_the_command_reports_what_is_left_held(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import live_contract

    db = cli_yard["db"]
    contract_id = live_contract(db, cli_yard, deposit="500.00")  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract_id, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,
    )
    payload = invoke_json(
        [
            "contract",
            "deposit",
            "forfeit",
            contract_id,
            "--amount",
            "75.00",
            "--reason",
            "lost gate key",
            "--on",
            "2026-06-01",
        ],
        db=db,
    )[1]
    assert payload["forfeited_cents"] == 7500
    assert payload["reason"] == "lost gate key"
    body = ok(
        [
            "contract",
            "deposit",
            "forfeit",
            contract_id,
            "--amount",
            "25.00",
            "--reason",
            "scuffed pontoon",
            "--on",
            "2026-06-02",
        ],
        db=db,
    )
    assert "deposit forfeited" in body
    assert "still held" in body
