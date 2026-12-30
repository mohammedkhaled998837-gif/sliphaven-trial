"""What the marina kept out of deposits, and what it said it was for.

The report is the answer to an owner who asks where their deposit went, so it has to
show every kept penny with its reason, add the reasons up, and stay inside the window
it was asked about.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.deposits import forfeit_deposit, take_deposit
from sliphaven.domain.reports.forfeits import build_forfeits
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from tests import factories
from tests.cli_runner import invoke_json, ok

PERIOD = DateRange(date(2026, 5, 1), date(2026, 11, 1))


@pytest.fixture()
def two_contracts(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_monthly_yard(connection, clock)
    made = []
    for berth_deposit in ("500.00", "300.00"):
        contract = factories.make_yard_contract(
            connection,
            clock,
            stack,
            period=PERIOD,
            deposit=Money.parse(berth_deposit),
        )
        take_deposit(
            connection,
            clock,
            contract.id,
            Money.parse(berth_deposit),
            moved_on=date(2026, 5, 1),
            actor="ops",
        )
        made.append(contract)
    return connection, clock, made


def test_every_kept_deposit_is_named_with_its_reason(two_contracts) -> None:
    connection, clock, contracts = two_contracts
    forfeit_deposit(
        connection,
        clock,
        contracts[0].id,
        Money.parse("120.00"),
        reason="broken cleat",
        moved_on=date(2026, 10, 3),
        actor="ops",
    )
    forfeit_deposit(
        connection,
        clock,
        contracts[1].id,
        Money.parse("80.00"),
        reason="broken cleat",
        moved_on=date(2026, 10, 4),
        actor="ops",
    )
    found = build_forfeits(connection, PERIOD)
    assert len(found.rows) == 2
    assert found.total == Money.parse("200.00")
    assert found.owners == 2
    assert {row.reason for row in found.rows} == {"broken cleat"}


def test_the_reasons_are_added_up_largest_first(two_contracts) -> None:
    connection, clock, contracts = two_contracts
    for contract, amount, reason in (
        (contracts[0], "120.00", "broken cleat"),
        (contracts[0], "40.00", "lost key"),
        (contracts[1], "30.00", "lost key"),
    ):
        forfeit_deposit(
            connection,
            clock,
            contract.id,
            Money.parse(amount),
            reason=reason,
            moved_on=date(2026, 10, 3),
            actor="ops",
        )
    grouped = build_forfeits(connection, PERIOD).by_reason()
    assert list(grouped) == ["broken cleat", "lost key"]
    assert grouped["lost key"] == Money.parse("70.00")


def test_a_forfeit_outside_the_window_is_not_counted(two_contracts) -> None:
    connection, clock, contracts = two_contracts
    forfeit_deposit(
        connection,
        clock,
        contracts[0].id,
        Money.parse("120.00"),
        reason="broken cleat",
        moved_on=date(2026, 10, 3),
        actor="ops",
    )
    june = build_forfeits(connection, month_bounds(2026, 6))
    assert june.rows == ()
    assert june.total.is_zero


def test_a_refund_is_not_a_forfeit(two_contracts) -> None:
    connection, clock, contracts = two_contracts
    from sliphaven.domain.deposits import refund_deposit

    refund_deposit(
        connection,
        clock,
        contracts[0].id,
        Money.parse("500.00"),
        moved_on=date(2026, 10, 5),
        actor="ops",
    )
    assert build_forfeits(connection, PERIOD).rows == ()


def test_the_command_prints_the_lines_and_the_total(cli_yard: dict[str, object]) -> None:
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
    payload = invoke_json(["report", "forfeits", "--month", "2026-06"], db=db)[1]
    assert payload["total_cents"] == 9000
    assert payload["by_reason_cents"] == {"broken cleat at C4": 9000}
    body = ok(["report", "forfeits", "--month", "2026-06"], db=db)
    assert "broken cleat at C4" in body
    assert "kept" in body
