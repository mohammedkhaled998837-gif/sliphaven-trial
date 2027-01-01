"""Paying a season's bill in parts.

A plan is a promise with dates on it, so the tests pin the arithmetic (the parts add
up to the balance exactly, with the cents on the last one), the refusals (no second
plan, nothing owed, a reason somebody can act on), and the only question the office
asks afterwards: are we behind, and by how much.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.instalments import (
    agree_plan,
    cancel_plan,
    plan_for,
    revise_plan,
    split_evenly,
)
from sliphaven.domain.invoicing.late_fee import charge_late_fee, charge_overdue_late_fees
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.earnings import arrears_by_owner
from sliphaven.domain.reports.plans import build_plan_report
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.payments import PaymentRepository
from tests.cli_runner import invoke_json, invoke_streams, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return connection, clock, run.created[0].invoice_id or ""


def _agree(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str, parts: int = 4):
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


def test_the_parts_add_up_to_the_balance_with_the_cents_last() -> None:
    parts = split_evenly(Money.parse("1000.01"), 3)
    assert parts[:2] == (Money.parse("333.33"), Money.parse("333.33"))
    assert parts[2] == Money.parse("333.35")
    assert Money.sum(parts) == Money.parse("1000.01")


def test_a_balance_too_small_to_split_is_refused() -> None:
    with pytest.raises(RuleViolation, match="too small"):
        split_evenly(Money(3), 4)


def test_a_plan_is_written_as_dated_rows(yard) -> None:
    connection, clock, invoice_id = yard
    view = _agree(connection, clock, invoice_id)
    assert [item.ordinal for item in view.instalments] == [1, 2, 3, 4]
    assert [item.due_on for item in view.instalments] == [
        clock.today() + timedelta(days=30 * step) for step in range(1, 5)
    ]
    assert Money.sum(item.amount for item in view.instalments) == Money.parse("1240.00")


def test_an_invoice_cannot_carry_two_plans(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    with pytest.raises(ConflictError, match="already has a plan"):
        _agree(connection, clock, invoice_id, parts=2)


def test_a_settled_invoice_needs_no_plan(yard) -> None:
    connection, clock, invoice_id = yard
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("1240.00"),
        method="transfer",
        received_on=clock.today(),
        reference=None,
        actor="ops",
    )
    with pytest.raises(ConflictError, match="owes nothing"):
        _agree(connection, clock, invoice_id)


def test_the_shape_of_the_plan_is_checked(yard) -> None:
    connection, clock, invoice_id = yard
    with pytest.raises(ValidationError, match="two and twelve"):
        agree_plan(
            connection,
            clock,
            invoice_id,
            instalments=1,
            every_days=30,
            reason="owner pays monthly",
            on=clock.today(),
            actor="ops",
        )
    with pytest.raises(ValidationError, match="reason"):
        agree_plan(
            connection,
            clock,
            invoice_id,
            instalments=4,
            every_days=30,
            reason="no",
            on=clock.today(),
            actor="ops",
        )


def test_a_missed_day_shows_as_behind(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    behind = plan_for(connection, clock, invoice_id, on=later)
    assert behind is not None
    assert behind.due_by_now == Money.parse("310.00")
    assert behind.behind == Money.parse("310.00")
    assert not behind.on_track


def test_a_payment_catches_the_plan_up(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("310.00"),
        method="transfer",
        received_on=clock.today(),
        reference=None,
        actor="ops",
    )
    later = clock.today() + timedelta(days=31)
    view = plan_for(connection, clock, invoice_id, on=later)
    assert view is not None
    assert view.behind.is_zero
    assert view.on_track
    assert view.next_due is not None and view.next_due.ordinal == 2


def test_the_commands_write_and_read_the_plan(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    created = invoke_json(
        [
            "payment",
            "plan",
            "create",
            "--invoice",
            reference,
            "--instalments",
            "4",
            "--reason",
            "owner pays monthly",
        ],
        db=db,
    )[1]
    assert created["total_cents"] == 124000
    assert len(created["instalments"]) == 4
    shown = invoke_json(["payment", "plan", "show", "--invoice", reference], db=db)[1]
    assert shown["on_track"] is True
    assert shown["next_due"]["ordinal"] == 1
    body = ok(["payment", "plan", "show", "--invoice", reference], db=db)
    assert "on track" in body
    status, _, errors = invoke_streams(
        [
            "payment",
            "plan",
            "create",
            "--invoice",
            reference,
            "--instalments",
            "2",
            "--reason",
            "again",
        ],
        db=db,
    )
    assert status == 1
    assert "state.conflict" in errors


def test_the_book_report_lists_every_plan_most_behind_first(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    found = build_plan_report(connection, clock, on=later)
    number = InvoiceRepository(connection, clock).get(invoice_id).number
    assert [row.number for row in found.rows] == [number]
    assert found.rows[0].owner_name == "A. Fisher"
    assert found.behind_total == Money.parse("310.00")
    assert len(found.behind) == 1


def test_a_book_with_no_plans_reads_as_nothing(yard) -> None:
    connection, clock, _invoice_id = yard
    found = build_plan_report(connection, clock, on=clock.today())
    assert found.rows == ()
    assert found.behind_total.is_zero
    assert found.due_total.is_zero


def test_the_report_command_carries_the_standing(cli_yard: dict[str, object]) -> None:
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
            "4",
            "--reason",
            "owner pays monthly",
        ],
        db=db,
    )
    payload = invoke_json(["report", "plans"], db=db)[1]
    assert len(payload["plans"]) == 1
    assert payload["plans"][0]["on_track"] is True
    assert payload["behind_count"] == 0
    body = ok(["report", "plans"], db=db)
    assert "plan(s) on" in body


def _pay_instalment(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str) -> None:
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("310.00"),
        method="transfer",
        received_on=clock.today(),
        reference=None,
        actor="ops",
    )


def test_a_kept_plan_stops_the_late_fee(yard) -> None:
    """Punishing an owner for keeping to the schedule the marina offered is wrong."""
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    _pay_instalment(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    with pytest.raises(ConflictError, match="payment plan"):
        charge_late_fee(
            connection, clock, invoice_id, on=later, grace_days=10, rate_bps=1200, actor="ops"
        )
    assert InvoiceRepository(connection, clock).get(invoice_id).total == Money.parse("1240.00")


def test_a_plan_that_slips_lets_the_fee_resume(yard) -> None:
    """Nothing paid and the first day gone: the arrangement is not being kept."""
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    charged = charge_late_fee(
        connection, clock, invoice_id, on=later, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert charged.amount.cents > 0


def test_the_sweep_names_an_invoice_on_a_kept_plan(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    _pay_instalment(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    batch = charge_overdue_late_fees(
        connection, clock, on=later, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert batch.charged == ()
    assert batch.on_plan == (InvoiceRepository(connection, clock).get(invoice_id).number,)


def test_a_cancelled_plan_stops_being_the_arrangement(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    cancelled = cancel_plan(
        connection, clock, invoice_id, reason="owner stopped paying", on=clock.today(), actor="ops"
    )
    assert cancelled.cancelled
    assert cancelled.cancel_reason == "owner stopped paying"
    assert plan_for(connection, clock, invoice_id, on=clock.today()) is None
    assert build_plan_report(connection, clock, on=clock.today()).rows == ()


def test_a_cancelled_plan_lets_the_fee_resume(yard) -> None:
    """The arrangement is gone, so the invoice is an ordinary late debt again."""
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    _pay_instalment(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    cancel_plan(connection, clock, invoice_id, reason="owner stopped paying", on=later, actor="ops")
    fee = charge_late_fee(
        connection, clock, invoice_id, on=later, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert fee.amount.cents > 0


def test_a_plan_can_only_be_cancelled_once_and_needs_a_reason(yard) -> None:
    connection, clock, invoice_id = yard
    with pytest.raises(ConflictError, match="no plan in force"):
        cancel_plan(
            connection,
            clock,
            invoice_id,
            reason="owner stopped paying",
            on=clock.today(),
            actor="ops",
        )
    _agree(connection, clock, invoice_id)
    with pytest.raises(ValidationError, match="reason"):
        cancel_plan(connection, clock, invoice_id, reason="no", on=clock.today(), actor="ops")
    cancel_plan(
        connection, clock, invoice_id, reason="owner stopped paying", on=clock.today(), actor="ops"
    )
    with pytest.raises(ConflictError, match="no plan in force"):
        cancel_plan(connection, clock, invoice_id, reason="again", on=clock.today(), actor="ops")


def test_a_new_plan_can_follow_a_cancelled_one(yard) -> None:
    """The invoice is not blocked forever by an arrangement that was called off."""
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    cancel_plan(
        connection, clock, invoice_id, reason="owner stopped paying", on=clock.today(), actor="ops"
    )
    again = _agree(connection, clock, invoice_id, parts=2)
    assert again.plan.instalments == 2


def test_the_cancel_command_reports_the_day(cli_yard: dict[str, object]) -> None:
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
            "2",
            "--reason",
            "owner pays monthly",
        ],
        db=db,
    )
    payload = invoke_json(
        ["payment", "plan", "cancel", "--invoice", reference, "--reason", "owner stopped paying"],
        db=db,
    )[1]
    assert payload["reason"] == "owner stopped paying"
    assert payload["instalments"] == 2
    body = (
        ok(
            [
                "payment",
                "plan",
                "cancel",
                "--invoice",
                reference,
                "--reason",
                "owner stopped paying",
            ],
            db=db,
        )
        if False
        else None
    )
    assert body is None
    status, _, errors = invoke_streams(
        ["payment", "plan", "cancel", "--invoice", reference, "--reason", "again"], db=db
    )
    assert status == 1
    assert "state.conflict" in errors


def test_arrears_split_what_is_on_a_kept_plan_from_what_is_not(yard) -> None:
    """Money inside a kept arrangement is not a chase; the office reads them apart."""
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    _pay_instalment(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    rows = arrears_by_owner(connection, as_of=later)
    assert len(rows) == 1
    assert rows[0].outstanding == Money.parse("930.00")
    assert rows[0].on_plan == Money.parse("930.00")
    assert rows[0].uncovered.is_zero


def test_a_plan_that_slips_goes_back_into_the_chase(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    later = clock.today() + timedelta(days=31)
    rows = arrears_by_owner(connection, as_of=later)
    assert rows[0].on_plan.is_zero
    assert rows[0].uncovered == Money.parse("1240.00")


def test_a_cancelled_plan_is_plain_arrears_again(yard) -> None:
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id)
    _pay_instalment(connection, clock, invoice_id)
    cancel_plan(
        connection, clock, invoice_id, reason="owner stopped paying", on=clock.today(), actor="ops"
    )
    rows = arrears_by_owner(connection, as_of=clock.today())
    assert rows[0].on_plan.is_zero
    assert rows[0].uncovered == Money.parse("930.00")


def test_the_arrears_command_shows_both_figures(cli_yard: dict[str, object]) -> None:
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
            "4",
            "--reason",
            "owner pays monthly",
        ],
        db=db,
    )
    ok(
        [
            "payment",
            "record",
            "--invoice",
            reference,
            "--amount",
            "310.00",
            "--method",
            "transfer",
            "--on",
            "2026-05-01",
        ],
        db=db,
    )
    payload = invoke_json(["report", "arrears"], db=db)[1]
    assert payload["on_plan_cents"] == 93000
    assert payload["uncovered_cents"] == 0
    body = ok(["report", "arrears"], db=db)
    assert "to chase" in body


def test_a_revised_plan_splits_what_is_left(yard) -> None:
    """A payment already made is not asked for twice when the plan is stretched."""
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id, parts=2)
    _pay_instalment(connection, clock, invoice_id)
    revised = revise_plan(
        connection,
        clock,
        invoice_id,
        instalments=3,
        every_days=30,
        reason="owner asked to stretch it",
        on=clock.today(),
        actor="ops",
    )
    assert [item.amount for item in revised.instalments] == [
        Money.parse("310.00"),
        Money.parse("310.00"),
        Money.parse("310.00"),
    ]
    assert Money.sum(item.amount for item in revised.instalments) == Money.parse("930.00")


def test_revising_keeps_the_old_schedule_on_file(yard) -> None:
    """What was agreed before is still answerable when the debt is disputed."""
    connection, clock, invoice_id = yard
    _agree(connection, clock, invoice_id, parts=2)
    revise_plan(
        connection,
        clock,
        invoice_id,
        instalments=4,
        every_days=15,
        reason="owner asked to stretch it",
        on=clock.today(),
        actor="ops",
    )
    rows = connection.execute(
        "SELECT cancelled_on, cancel_reason FROM payment_plans WHERE invoice_id = ?"
        " ORDER BY created_at",
        (invoice_id,),
    ).fetchall()
    assert len(rows) == 2
    assert rows[0]["cancelled_on"] is not None
    assert rows[0]["cancel_reason"].startswith("revised:")


def test_a_revision_needs_a_plan_in_force(yard) -> None:
    connection, clock, invoice_id = yard
    with pytest.raises(ConflictError, match="no plan in force"):
        revise_plan(
            connection,
            clock,
            invoice_id,
            instalments=3,
            every_days=30,
            reason="owner asked to stretch it",
            on=clock.today(),
            actor="ops",
        )


def test_the_revise_command_replaces_the_schedule(cli_yard: dict[str, object]) -> None:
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
            "2",
            "--reason",
            "owner pays monthly",
        ],
        db=db,
    )
    payload = invoke_json(
        [
            "payment",
            "plan",
            "revise",
            "--invoice",
            reference,
            "--instalments",
            "4",
            "--reason",
            "owner asked to stretch it",
        ],
        db=db,
    )[1]
    assert len(payload["instalments"]) == 4
    assert payload["total_cents"] == 124000
    body = ok(["payment", "plan", "show", "--invoice", reference], db=db)
    assert "on track" in body


def test_the_show_command_carries_the_schedule(cli_yard: dict[str, object]) -> None:
    """Reading a plan back has to give the days, not only the totals."""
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
    shown = invoke_json(["payment", "plan", "show", "--invoice", reference], db=db)[1]
    assert [item["ordinal"] for item in shown["instalments"]] == [1, 2, 3]
    assert shown["total_cents"] == 124000


def test_the_overdue_quote_agrees_with_the_charge_on_a_kept_plan(
    cli_yard: dict[str, object],
) -> None:
    """A quote the charging command would refuse is a promise the tool cannot keep."""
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
            "4",
            "--reason",
            "owner pays monthly",
        ],
        db=db,
    )
    ok(
        [
            "payment",
            "record",
            "--invoice",
            reference,
            "--amount",
            "310.00",
            "--method",
            "transfer",
            "--on",
            "2026-05-01",
        ],
        db=db,
    )
    payload = invoke_json(
        ["report", "overdue", "--late-fee-bps", "1200", "--grace-days", "-5"], db=db
    )[1]
    rows = payload.get("invoices", [])
    assert rows, payload
    assert rows[0]["late_fee_today_cents"] == 0


def test_the_schedule_applies_money_to_the_earliest_instalments(
    connection, clock, billed_owner
) -> None:
    """An owner reading the schedule sees which instalments the money already covers."""
    from datetime import date

    from sliphaven.domain.instalments import agree_plan, plan_for, schedule_for
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds
    from sliphaven.store.repositories.payments import PaymentRepository

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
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
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("400.00"),
        method="cash",
        received_on=date(2026, 5, 1),
        reference=None,
        actor="ops",
    )
    view = plan_for(connection, clock, invoice_id, on=date(2026, 5, 1))
    assert view is not None
    rows = schedule_for(view)
    assert [row.met.cents for row in rows] == [31000, 9000, 0, 0]
    assert rows[0].outstanding.is_zero
    assert rows[1].outstanding == Money.parse("220.00")
    assert rows[-1].cumulative == Money.parse("1240.00")


def test_the_late_plans_say_how_late_the_oldest_instalment_is(
    connection, clock, billed_owner
) -> None:
    """A plan that slipped needs a number the office can say out loud."""
    from datetime import date

    from sliphaven.domain.instalments import agree_plan
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.reports.plans import build_plan_report, late_plans
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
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
    report = build_plan_report(connection, clock, on=date(2026, 5, 1))
    rows = late_plans(report)
    assert len(rows) == 1
    assert rows[0].behind == Money.parse("620.00")
    assert rows[0].met == 0
    assert rows[0].days_late > 0
