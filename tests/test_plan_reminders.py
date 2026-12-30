"""Chasing a slipped payment plan, and leaving a kept one alone.

A plan is an agreement, so a reminder about it names what is behind rather than walking the
dunning ladder. An owner who is keeping to the schedule is never chased, and an invoice with
no plan is reminded the ordinary way.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.instalments import agree_plan
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reminders import remind_plan
from sliphaven.errors import ConflictError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.store.repositories.payments import PaymentRepository
from tests.cli_runner import invoke_json, ok, status_of

MAY = month_bounds(2026, 5)
TODAY = date(2026, 5, 1)


@pytest.fixture()
def planned(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    agree_plan(
        connection,
        clock,
        invoice_id,
        instalments=4,
        every_days=30,
        reason="season paid in four",
        on=date(2026, 2, 1),
        actor="ops",
    )
    return connection, clock, invoice_id


def _remind(connection, clock, invoice_id, on=TODAY):
    return remind_plan(
        connection,
        clock,
        invoice_id,
        channel="email",
        sent_on=on,
        note="asked which day suits",
        actor="ops",
    )


def test_an_owner_behind_on_the_plan_is_told_what_is_behind(planned) -> None:
    connection, clock, invoice_id = planned
    made = _remind(connection, clock, invoice_id)
    assert made.slip == Money.parse("620.00")
    assert "620.00 behind" in made.reminder.note
    assert "asked which day suits" in made.reminder.note
    assert made.view.next_due is not None


def test_an_owner_who_paid_the_first_instalment_is_not_chased(planned) -> None:
    connection, clock, invoice_id = planned
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("620.00"),
        method="cash",
        received_on=date(2026, 5, 1),
        reference=None,
        actor="ops",
    )
    with pytest.raises(ConflictError) as caught:
        _remind(connection, clock, invoice_id)
    assert "keeping to the plan" in str(caught.value)


def test_an_invoice_without_a_plan_is_reminded_the_ordinary_way(
    connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict
) -> None:
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    with pytest.raises(ConflictError) as caught:
        _remind(connection, clock, invoice_id)
    assert "no plan" in str(caught.value)


def test_a_called_off_plan_is_history_and_the_invoice_is_reminded_instead(planned) -> None:
    connection, clock, invoice_id = planned
    from sliphaven.domain.instalments import cancel_plan

    cancel_plan(
        connection, clock, invoice_id, reason="owner left the marina", on=TODAY, actor="ops"
    )
    with pytest.raises(ConflictError) as caught:
        _remind(connection, clock, invoice_id)
    assert "no plan" in str(caught.value)


def test_the_command_refuses_a_plan_nobody_has_missed_yet(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    ok(
        [
            "payment",
            "plan",
            "create",
            "--invoice",
            number,
            "--instalments",
            "4",
            "--every-days",
            "30",
            "--reason",
            "season paid in four",
        ],
        db=db,
    )
    assert (
        status_of(
            ["remind", "plan", number, "--channel", "email", "--on", "2026-05-01"],
            db=db,
        )
        != 0
    )
    body = ok(
        ["remind", "invoice", number, "--channel", "email", "--on", "2026-05-01"],
        db=db,
    )
    assert "notice recorded" in body
