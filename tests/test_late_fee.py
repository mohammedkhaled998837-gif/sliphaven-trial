"""Charging a fee for money that arrived late.

The rule is arithmetic anyone can check, so the tests pin the arithmetic: a
balance, a rate in basis points and a number of days produce one exact amount. The
rest of the tests are the refusals, because a fee charged twice or on an invoice
nobody owes is money taken from an owner by mistake.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.late_fee import (
    accrual_for,
    amount_for,
    charge_late_fee,
    charge_overdue_late_fees,
    fee_still_due,
    late_fee_for,
)
from sliphaven.domain.invoicing.posting import void_invoice
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.enums import Account
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import billed_contract

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    """The shared monthly contract, ready to bill at 1240.00 a month."""
    return connection, clock, billed_owner


def billed_invoice(connection: sqlite3.Connection, clock: FixedClock) -> str:
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return run.created[0].invoice_id or ""


def test_the_amount_is_the_balance_times_the_rate_times_the_days() -> None:
    # 1000.00 at 12% a year for 10 days: 1,200,000,000 / 3,650,000 = 328.77 cents.
    assert amount_for(Money.parse("1000.00"), days_late=10, rate_bps=1200) == Money(329)
    assert amount_for(Money.parse("1000.00"), days_late=365, rate_bps=1200) == Money.parse("120.00")
    assert amount_for(Money.parse("1.00"), days_late=1, rate_bps=100) == Money(0)


def test_a_fee_is_only_earned_after_the_grace_period(yard) -> None:
    connection, clock, _ids = yard
    invoice = InvoiceRepository(connection, clock).get(billed_invoice(connection, clock))
    assert invoice.issued_on is not None
    with pytest.raises(RuleViolation, match="not late yet"):
        late_fee_for(invoice, on=invoice.issued_on, grace_days=10, rate_bps=1200)
    earned = late_fee_for(
        invoice, on=invoice.issued_on + timedelta(days=11), grace_days=10, rate_bps=1200
    )
    assert earned.days_late == 1
    assert earned.due_on == invoice.issued_on + timedelta(days=10)


def test_a_draft_or_a_settled_invoice_earns_no_fee(yard) -> None:
    connection, clock, _ids = yard
    invoices = InvoiceRepository(connection, clock)
    invoice = invoices.get(billed_invoice(connection, clock))
    invoices.write_off(
        invoice.id,
        invoice.total,
        reason="uncollectable",
        written_on=date(2026, 6, 1),
        actor="ops",
    )
    with pytest.raises(ConflictError, match="nothing is outstanding"):
        late_fee_for(invoices.get(invoice.id), on=date(2026, 7, 1), grace_days=0, rate_bps=1200)
    with pytest.raises(ValidationError, match="positive"):
        late_fee_for(invoice, on=date(2026, 7, 1), grace_days=0, rate_bps=0)


def test_charging_the_fee_writes_a_line_a_posting_and_a_record(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    fee = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=date(2026, 6, 20),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
    )
    assert fee.amount.cents > 0
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.total == Money.parse("1240.00") + fee.amount
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.LATE_FEE_REVENUE) == -fee.amount
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("1240.00") + fee.amount
    with pytest.raises(ConflictError, match="already been charged"):
        charge_late_fee(
            connection,
            clock,
            invoice_id,
            on=date(2026, 6, 20),
            grace_days=10,
            rate_bps=1200,
            actor="ops",
        )


def test_a_dry_run_charges_nothing(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    fee = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=date(2026, 6, 20),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
        dry_run=True,
    )
    assert fee.amount.cents > 0
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.total == Money.parse("1240.00")
    assert LedgerRepository(connection, clock).balance(Account.LATE_FEE_REVENUE).is_zero


def test_the_command_charges_a_fee_and_refuses_a_second_one(
    cli_yard: dict[str, object], desk_day
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    reference = str(invoice["number"])
    shown = invoke_json(["invoice", "show", reference], db=db)[1]
    # The yard is billed on the day the command runs, so the late date is worked
    # out from the issue date rather than written into the test.
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    payload = invoke_json(
        flags("invoice late-fee", reference, on=late.isoformat(), rate_bps=1200, grace_days=10),
        db=db,
    )[1]
    assert payload["amount_cents"] > 0
    assert payload["days_late"] > 0
    status, _, errors = invoke_streams(
        flags("invoice late-fee", reference, on=late.isoformat(), rate_bps=1200, grace_days=10),
        db=db,
    )
    assert status == 1
    assert "state.conflict" in errors
    after = invoke_json(["invoice", "show", reference], db=db)[1]
    assert after["total_cents"] > int(shown["total_cents"])
    assert ok(["invoice", "show", reference], db=db)


def test_voiding_the_invoice_takes_the_fee_back_off_the_books(yard) -> None:
    """A fee on an invoice that should never have been raised is not revenue."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    fee = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=date(2026, 6, 20),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
    )
    void_invoice(connection, clock, invoice_id, reason="Raised twice", actor="ops")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.LATE_FEE_REVENUE).is_zero
    assert ledger.balance(Account.RECEIVABLE).is_zero
    assert ledger.balance(Account.BERTH_REVENUE).is_zero
    # The record of the fee stays: the office charged it, and the trail says so.
    assert [
        record.amount for record in LateFeeRepository(connection, clock).for_invoice(invoice_id)
    ] == [fee.amount]


def test_the_invoice_screen_names_the_fee_and_how_it_was_worked_out(
    cli_yard: dict[str, object], desk_day
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    reference = str(invoice["number"])
    shown = invoke_json(["invoice", "show", reference], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    ok(
        flags("invoice late-fee", reference, on=late.isoformat(), rate_bps=1200, grace_days=10),
        db=db,
    )
    after = invoke_json(["invoice", "show", reference], db=db)[1]
    assert len(after["late_fees"]) == 1
    days_late = after["late_fees"][0]["days_late"]
    assert days_late > 0
    assert after["late_fees"][0]["rate_bps"] == 1200
    body = ok(["invoice", "show", reference], db=db)
    assert "late fees:" in body
    assert f"accrued to day {days_late} at 12.00%" in body
    summary = invoke_json(["report", "summary"], db=db)[1]
    assert summary["late_fees_charged_cents"] == after["late_fees"][0]["amount_cents"]


def test_one_sweep_charges_every_overdue_invoice(yard) -> None:
    """The morning sweep: charge each overdue invoice once, and skip the rest."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    batch = charge_overdue_late_fees(
        connection, clock, on=date(2026, 6, 20), grace_days=10, rate_bps=1200, actor="ops"
    )
    assert [fee.invoice.id for fee in batch.charged] == [invoice_id]
    assert batch.already_charged == ()
    assert batch.total == batch.charged[0].amount
    again = charge_overdue_late_fees(
        connection, clock, on=date(2026, 6, 20), grace_days=10, rate_bps=1200, actor="ops"
    )
    assert again.charged == ()
    assert again.already_charged == (batch.charged[0].invoice.number,)


def test_a_dry_sweep_charges_nothing(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    batch = charge_overdue_late_fees(
        connection,
        clock,
        on=date(2026, 6, 20),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
        dry_run=True,
    )
    assert len(batch.charged) == 1
    assert InvoiceRepository(connection, clock).get(invoice_id).total == Money.parse("1240.00")


def test_the_sweep_answers_through_the_parser(cli_yard: dict[str, object], desk_day) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    payload = invoke_json(
        flags(
            "invoice late-fee", all_overdue=True, on=late.isoformat(), rate_bps=1200, grace_days=10
        ),
        db=db,
    )[1]
    assert [item["invoice"] for item in payload["charged"]] == [invoice["number"]]
    assert payload["total_cents"] > 0
    second = invoke_json(
        flags(
            "invoice late-fee", all_overdue=True, on=late.isoformat(), rate_bps=1200, grace_days=10
        ),
        db=db,
    )[1]
    assert second["charged"] == []
    assert second["already_charged"] == [invoice["number"]]


def test_the_owner_screen_carries_the_fees_charged_to_them(
    cli_yard: dict[str, object], desk_day
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    owner = str(cli_yard["owner"])
    before = invoke_json(["owner", "show", owner], db=db)[1]
    assert before["late_fees_charged_cents"] == 0
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    ok(
        flags(
            "invoice late-fee",
            str(invoice["number"]),
            on=late.isoformat(),
            rate_bps=1200,
            grace_days=10,
        ),
        db=db,
    )
    after = invoke_json(["owner", "show", owner], db=db)[1]
    assert after["late_fees_charged_cents"] > 0
    assert len(after["late_fees"]) == 1
    assert after["late_fees"][0]["invoice"] == invoice["number"]
    assert "late fees charged" in ok(["owner", "show", owner], db=db)


def test_a_rate_above_one_hundred_percent_a_year_is_refused(yard) -> None:
    """Basis points are easy to mistype; a rate over the ceiling is a typo."""
    connection, clock, _ids = yard
    invoice = InvoiceRepository(connection, clock).get(billed_invoice(connection, clock))
    with pytest.raises(ValidationError, match="cannot exceed 100%"):
        late_fee_for(invoice, on=date(2026, 7, 1), grace_days=0, rate_bps=10_001)
    assert (
        late_fee_for(invoice, on=date(2026, 7, 1), grace_days=0, rate_bps=10_000).amount.cents > 0
    )


def test_a_cancelled_stay_earns_no_late_fee_on_its_invoice(
    cli_yard: dict[str, object], desk_day
) -> None:
    """The invoice of a cancelled stay is still an invoice; a fee on it is refused
    while it is void, and the sweep leaves it alone."""
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    reference = str(invoice["number"])
    desk_day(date(2026, 5, 20))
    ok(["invoice", "void", reference, "--reason", "Raised on the wrong berth"], db=db)
    shown = invoke_json(["invoice", "show", reference], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    status, _, errors = invoke_streams(
        flags("invoice late-fee", reference, on=late.isoformat(), rate_bps=1200, grace_days=10),
        db=db,
    )
    assert status == 1
    assert "state.conflict" in errors
    assert "only an issued invoice" in errors
    swept = invoke_json(
        flags(
            "invoice late-fee", all_overdue=True, on=late.isoformat(), rate_bps=1200, grace_days=10
        ),
        db=db,
    )[1]
    assert swept["charged"] == []


def test_the_invoice_list_says_which_invoices_carry_a_fee(
    cli_yard: dict[str, object], desk_day
) -> None:
    """A list the office scans: the fees have to be a column, not a surprise."""
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    assert invoice["late_fee_cents"] == 0
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    ok(
        flags(
            "invoice late-fee",
            str(invoice["number"]),
            on=late.isoformat(),
            rate_bps=1200,
            grace_days=10,
        ),
        db=db,
    )
    after = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    assert after["late_fee_cents"] > 0
    assert "fees" in ok(["invoice", "list"], db=db)


def _late_days(issued: date) -> tuple[date, date]:
    """Day one and day two late, for a grace period of ten days."""
    return issued + timedelta(days=11), issued + timedelta(days=12)


def test_the_second_day_charges_only_that_day(yard) -> None:
    """A daily sweep charges each day once instead of the first day every morning."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    first_on, second_on = _late_days(issued)
    first = charge_late_fee(
        connection, clock, invoice_id, on=first_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    second = charge_late_fee(
        connection, clock, invoice_id, on=second_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    whole = amount_for(Money.parse("1240.00"), days_late=2, rate_bps=1200)
    assert first.amount + second.amount == whole
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.total == Money.parse("1240.00") + whole
    assert invoice.outstanding == Money.parse("1240.00") + whole


def test_a_month_of_daily_charges_adds_up_to_one_months_fee(yard) -> None:
    """Thirty sweeps charge thirty days once each, not the sum of every day so far."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    charged = Money.zero()
    for day in range(11, 41):
        fee = charge_late_fee(
            connection,
            clock,
            invoice_id,
            on=issued + timedelta(days=day),
            grace_days=10,
            rate_bps=1200,
            actor="ops",
        )
        assert fee.amount.cents > 0
        charged = charged + fee.amount
    assert charged == amount_for(Money.parse("1240.00"), days_late=30, rate_bps=1200)


def test_the_fee_is_charged_on_the_balance_not_on_the_fees(yard) -> None:
    """The first fee must not become part of what the next fee is worked out on."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=issued + timedelta(days=11),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
    )
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    accrual = accrual_for(
        invoice,
        on=issued + timedelta(days=12),
        grace_days=10,
        rate_bps=1200,
        charged=LateFeeRepository(connection, clock).total_for_invoice(invoice_id),
    )
    assert accrual.principal == Money.parse("1240.00")
    assert accrual.accrued == amount_for(Money.parse("1240.00"), days_late=2, rate_bps=1200)


def test_the_sweep_charges_each_day_once(yard) -> None:
    """Two mornings of the same sweep come to one day's worth, not two of the first."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    first_on, second_on = _late_days(issued)
    first = charge_overdue_late_fees(
        connection, clock, on=first_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    second = charge_overdue_late_fees(
        connection, clock, on=second_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert [fee.invoice.id for fee in first.charged] == [invoice_id]
    assert [fee.invoice.id for fee in second.charged] == [invoice_id]
    assert first.total + second.total == amount_for(
        Money.parse("1240.00"), days_late=2, rate_bps=1200
    )


def test_the_quote_for_tomorrow_is_what_tomorrow_charges(yard) -> None:
    """The report and the charge agree after a fee has already been taken."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    first_on, second_on = _late_days(issued)
    charge_late_fee(
        connection, clock, invoice_id, on=first_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    charged = LateFeeRepository(connection, clock).total_for_invoice(invoice_id)
    quoted = fee_still_due(invoice.outstanding, charged=charged, days_late=2, rate_bps=1200)
    second = charge_late_fee(
        connection, clock, invoice_id, on=second_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert quoted == second.amount


def test_an_invoice_holding_nothing_but_fees_is_refused(yard) -> None:
    """Once the balance is paid, the fees left are not a base for more fees."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    issued = invoice.issued_on
    assert issued is not None
    fees = LateFeeRepository(connection, clock)
    with pytest.raises(ConflictError, match="nothing but late fees"):
        accrual_for(
            invoice,
            on=issued + timedelta(days=11),
            grace_days=10,
            rate_bps=1200,
            charged=invoice.outstanding,
        )
    assert fees.totals() == {}


def test_a_sweep_names_what_has_nothing_further_due(yard) -> None:
    """A balance paid down is not the same thing as a sweep run twice."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    first_on, second_on = _late_days(issued)
    charge_late_fee(
        connection, clock, invoice_id, on=first_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    connection.execute("UPDATE invoices SET paid_cents = 100000 WHERE id = ?", (invoice_id,))
    batch = charge_overdue_late_fees(
        connection, clock, on=second_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert batch.charged == ()
    assert batch.already_charged == ()
    assert batch.up_to_date == (invoice.number,)


def test_the_sweep_says_which_of_the_two_reasons_it_left_an_invoice(
    cli_yard: dict[str, object], desk_day
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    issued = invoke_json(["invoice", "show", reference], db=cli_yard)[1]["issued_on"]
    late_day = date.fromisoformat(issued) + timedelta(days=30)
    desk_day(late_day)
    late = late_day.isoformat()
    first = invoke_json(
        [
            "invoice",
            "late-fee",
            "--all-overdue",
            "--on",
            late,
            "--rate-bps",
            "1200",
            "--grace-days",
            "0",
        ],
        db=db,
    )[1]
    assert first["charged"]
    again = invoke_json(
        [
            "invoice",
            "late-fee",
            "--all-overdue",
            "--on",
            late,
            "--rate-bps",
            "1200",
            "--grace-days",
            "0",
        ],
        db=db,
    )[1]
    assert again["already_charged"] == [reference]
    assert again["up_to_date"] == []
    body = ok(
        [
            "invoice",
            "late-fee",
            "--all-overdue",
            "--on",
            late,
            "--rate-bps",
            "1200",
            "--grace-days",
            "0",
        ],
        db=db,
    )
    assert "already charged today" in body
    assert "nothing further due" not in body


def test_a_charge_on_an_invoice_already_paid_down_is_refused(yard) -> None:
    """One invoice, not a sweep: the office is told, not quietly given nothing."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    first_on, second_on = _late_days(issued)
    charge_late_fee(
        connection, clock, invoice_id, on=first_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    connection.execute("UPDATE invoices SET paid_cents = 100000 WHERE id = ?", (invoice_id,))
    with pytest.raises(RuleViolation, match="already been charged"):
        charge_late_fee(
            connection, clock, invoice_id, on=second_on, grace_days=10, rate_bps=1200, actor="ops"
        )


def test_a_dry_run_quotes_what_the_charge_then_takes(yard) -> None:
    """A dry run writes nothing, so the figure it shows must be the figure that lands."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    on = issued + timedelta(days=11)
    quoted = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=on,
        grace_days=10,
        rate_bps=1200,
        actor="ops",
        dry_run=True,
    )
    assert InvoiceRepository(connection, clock).get(invoice_id).total == Money.parse("1240.00")
    charged = charge_late_fee(
        connection, clock, invoice_id, on=on, grace_days=10, rate_bps=1200, actor="ops"
    )
    assert charged.amount == quoted.amount


def test_a_fee_stops_at_the_day_the_marina_names(yard) -> None:
    """A debt past the line is a collection matter, not an interest matter."""
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    far = issued + timedelta(days=120)
    with pytest.raises(RuleViolation, match="stops charging"):
        charge_late_fee(
            connection,
            clock,
            invoice_id,
            on=far,
            grace_days=10,
            rate_bps=1200,
            actor="ops",
            stop_after_days=60,
        )
    assert InvoiceRepository(connection, clock).get(invoice_id).total == Money.parse("1240.00")


def test_a_fee_inside_the_line_is_charged(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    fee = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=issued + timedelta(days=20),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
        stop_after_days=60,
    )
    assert fee.amount.cents > 0


def test_the_sweep_names_what_is_past_the_line(yard) -> None:
    connection, clock, _ids = yard
    invoice_id = billed_invoice(connection, clock)
    issued = InvoiceRepository(connection, clock).get(invoice_id).issued_on
    assert issued is not None
    batch = charge_overdue_late_fees(
        connection,
        clock,
        on=issued + timedelta(days=120),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
        stop_after_days=60,
    )
    assert batch.charged == ()
    assert batch.too_old == (InvoiceRepository(connection, clock).get(invoice_id).number,)


def test_the_command_refuses_past_the_line(cli_yard: dict[str, object], desk_day) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    desk_day(date(2027, 6, 1))
    status, _, errors = invoke_streams(
        [
            "invoice",
            "late-fee",
            reference,
            "--on",
            "2027-06-01",
            "--rate-bps",
            "1200",
            "--grace-days",
            "0",
            "--stop-after-days",
            "60",
        ],
        db=db,
    )
    assert status == 1
    assert "stops charging" in errors


def test_a_waived_fee_is_not_charged_again(connection, clock, billed_owner) -> None:
    """The waiver is written on the fee, so the next sweep sees nothing left to charge."""
    from datetime import date

    from sliphaven.domain.invoicing.late_fee import charge_late_fee, waive_late_fee
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.periods import month_bounds
    from sliphaven.store.repositories.late_fees import LateFeeRepository

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    fee = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=date(2026, 6, 15),
        grace_days=0,
        rate_bps=1800,
        actor="ops",
    )
    waived = waive_late_fee(
        connection,
        clock,
        invoice_id,
        fee.amount,
        reason="the pump was down all week",
        on=date(2026, 6, 20),
        actor="ops",
    )
    assert waived.credited == fee.amount
    records = LateFeeRepository(connection, clock).for_invoice(invoice_id)
    assert records[0].waived == fee.amount
    assert records[0].waive_reason == "the pump was down all week"
    assert LateFeeRepository(connection, clock).total_for_invoice(invoice_id).is_zero


def test_a_waiver_cannot_exceed_the_fees_standing(connection, clock, billed_owner) -> None:
    import pytest

    from sliphaven.domain.invoicing.late_fee import waive_late_fee
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.errors import RuleViolation
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    with pytest.raises(RuleViolation):
        waive_late_fee(
            connection,
            clock,
            invoice_id,
            Money.parse("10.00"),
            reason="nothing was charged here",
            on=date(2026, 6, 20),
            actor="ops",
        )


def test_a_waiver_needs_a_reason_somebody_can_read(connection, clock, billed_owner) -> None:
    import pytest

    from sliphaven.domain.invoicing.late_fee import waive_late_fee
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.errors import ValidationError
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds

    run = bill_contracts(connection, clock, period=month_bounds(2026, 5), actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    with pytest.raises(ValidationError):
        waive_late_fee(
            connection,
            clock,
            invoice_id,
            Money.parse("1.00"),
            reason="no",
            on=date(2026, 6, 20),
            actor="ops",
        )
