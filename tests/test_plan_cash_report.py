"""What the plans on the book put in the bank in the months ahead.

The office agrees a schedule because it needs to know what is coming, so this report has
one job: turn the plans in force into the money they put in each month, once per
instalment, and leave out the ones nobody is keeping.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.instalments import agree_plan, cancel_plan
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.plan_cash import build_plan_cash
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from tests.cli_runner import invoke_json, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return connection, clock, run.created[0].invoice_id or ""


def _plan(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str, parts: int = 4):
    return agree_plan(
        connection,
        clock,
        invoice_id,
        instalments=parts,
        every_days=30,
        reason="owner pays monthly",
        on=clock.today(),
        actor="ops",
    )


def test_each_month_carries_the_instalments_that_fall_due(yard) -> None:
    connection, clock, invoice_id = yard
    _plan(connection, clock, invoice_id)
    found = build_plan_cash(connection, clock, on=clock.today(), months=6)
    assert found.count == 4
    assert found.total == Money.parse("1240.00")
    assert len(found.rows) == 4
    assert all(row.instalments == 1 for row in found.rows)


def test_an_instalment_already_past_is_not_counted_again(yard) -> None:
    connection, clock, invoice_id = yard
    _plan(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=61)
    found = build_plan_cash(connection, clock, on=later, months=6)
    assert found.count == 2
    assert found.total == Money.parse("620.00")


def test_a_cancelled_plan_puts_nothing_in_the_forecast(yard) -> None:
    connection, clock, invoice_id = yard
    _plan(connection, clock, invoice_id)
    cancel_plan(
        connection, clock, invoice_id, reason="owner stopped paying", on=clock.today(), actor="ops"
    )
    found = build_plan_cash(connection, clock, on=clock.today(), months=6)
    assert found.rows == ()
    assert found.total.is_zero


def test_the_window_cuts_the_far_months_off(yard) -> None:
    connection, clock, invoice_id = yard
    _plan(connection, clock, invoice_id, parts=6)
    narrow = build_plan_cash(connection, clock, on=clock.today(), months=2)
    wide = build_plan_cash(connection, clock, on=clock.today(), months=12)
    assert narrow.count == 2
    assert wide.count == 6


def test_the_command_prints_one_row_per_month(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    ok(
        [
            "payment",
            "plan",
            "create",
            "--invoice",
            reference,
            "--instalments",
            "3",
            "--reason",
            "owner pays monthly",
        ],
        db=db,
    )
    payload = invoke_json(["report", "plan-cash", "--months", "6"], db=db)[1]
    assert payload["instalments"] == 3
    assert payload["total_cents"] == 124000
    assert len(payload["rows"]) == 3
    body = ok(["report", "plan-cash", "--months", "6"], db=db)
    assert "instalment(s) promised" in body
