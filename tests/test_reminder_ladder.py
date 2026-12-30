"""The order the office chases an unpaid invoice in.

A reminder is not a money movement, but the ladder is where a marina either keeps a
customer or loses one: a first note, a second, and a final notice that says what
happens next. A fourth letter is not a fourth warning, it is a decision nobody made,
so the tool refuses it and names the two things that would settle the matter.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reminders import reminders_due
from sliphaven.errors import ConflictError
from sliphaven.periods import month_bounds
from sliphaven.store.repositories.reminders import LADDER, ReminderRepository, level_name
from tests.cli_runner import invoke_json, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return connection, clock, run.created[0].invoice_id or ""


def _send(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str, channel: str):
    return ReminderRepository(connection, clock).record(
        invoice_id=invoice_id,
        sent_on=clock.today(),
        channel=channel,
        note="",
        actor="ops",
    )


def test_the_first_three_notes_climb_the_ladder(yard) -> None:
    connection, clock, invoice_id = yard
    levels = [_send(connection, clock, invoice_id, "email").level for _ in range(3)]
    assert levels == [1, 2, 3]
    assert [level_name(level) for level in levels] == list(LADDER)


def test_a_fourth_letter_is_refused_with_the_two_ways_out(yard) -> None:
    connection, clock, invoice_id = yard
    for channel in ("email", "phone", "post"):
        _send(connection, clock, invoice_id, channel)
    with pytest.raises(ConflictError) as caught:
        _send(connection, clock, invoice_id, "email")
    assert "final notice" in caught.value.message
    assert "suspend" in caught.value.message
    assert caught.value.details.get("reminders") == 3


def test_the_ladder_is_per_invoice(yard) -> None:
    connection, clock, invoice_id = yard
    _send(connection, clock, invoice_id, "email")
    assert ReminderRepository(connection, clock).last_level(invoice_id) == 1
    assert ReminderRepository(connection, clock).last_level("inv_someone_else") == 0


def test_the_report_says_what_comes_next(yard) -> None:
    connection, clock, invoice_id = yard
    on = clock.today() + timedelta(days=30)
    first = reminders_due(connection, clock, on=on, quiet_days=14)
    assert [item.next_step for item in first] == ["first"]
    _send(connection, clock, invoice_id, "email")
    second = reminders_due(connection, clock, on=on, quiet_days=14)
    assert [item.next_step for item in second] == ["second"]
    assert second[0].reminders_sent == 1


def test_an_invoice_with_a_final_notice_says_so(yard) -> None:
    connection, clock, invoice_id = yard
    for channel in ("email", "phone", "post"):
        _send(connection, clock, invoice_id, channel)
    on = clock.today() + timedelta(days=30)
    found = reminders_due(connection, clock, on=on, quiet_days=14)
    assert [item.next_step for item in found] == ["final notice sent"]


def test_the_command_names_the_step_it_recorded(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    first = ok(["remind", "invoice", reference, "--channel", "email", "--on", "2026-06-01"], db=db)
    assert "first notice" in first
    payload = invoke_json(
        ["remind", "invoice", reference, "--channel", "phone", "--on", "2026-06-02"], db=db
    )[1]
    assert payload["level"] == 2
    assert payload["step"] == "second"


def test_the_report_carries_the_step(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "reminders", "--days", "0"], db=db)[1]
    assert payload["invoices"][0]["next_step"] == "first"
    assert payload["invoices"][0]["reminders_sent"] == 0
    body = ok(["report", "reminders", "--days", "0"], db=db)
    assert "next" in body
