"""What the marina charged in late fees, and what it came to.

An owner who asks why a balance grew is answered from this report, so it has to
name the invoice, the days late and the rate, and it has to add up to the same
figure the ledger holds in `late_fee_revenue`.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.late_fee import amount_for, charge_late_fee
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.late_fees import build_late_fee_report
from sliphaven.domain.reports.overdue import overdue_invoices
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import Account
from sliphaven.store.repositories.late_fees import LateFeeRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from tests.cli_runner import invoke_json, invoke_ok, ok
from tests.cli_yard import billed_contract

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    """The shared monthly contract, ready to bill at 1240.00 a month."""
    return connection, clock, billed_owner


def charged(connection: sqlite3.Connection, clock: FixedClock) -> Money:
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    fee = charge_late_fee(
        connection,
        clock,
        invoice_id,
        on=date(2026, 6, 20),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
    )
    return fee.amount


def test_the_report_lists_the_fee_and_totals_it(yard) -> None:
    connection, clock, _ids = yard
    amount = charged(connection, clock)
    report = build_late_fee_report(connection, DateRange(date(2026, 6, 1), date(2026, 7, 1)))
    assert [line.amount for line in report.fees] == [amount]
    assert report.fees[0].days_late == 40
    assert report.fees[0].rate_bps == 1200
    assert report.fees[0].invoice_number.startswith("INV-")
    assert report.total == amount
    assert LedgerRepository(connection, clock).balance(Account.LATE_FEE_REVENUE) == -amount


def test_a_period_with_no_fee_says_so(yard) -> None:
    connection, clock, _ids = yard
    charged(connection, clock)
    quiet = build_late_fee_report(connection, DateRange(date(2026, 1, 1), date(2026, 2, 1)))
    assert quiet.fees == ()
    assert quiet.total.is_zero


def test_the_command_answers_through_the_parser(cli_yard: dict[str, object], desk_day) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"]))
    late = late.replace(year=late.year + 1)
    desk_day(late)
    ok(
        [
            "invoice",
            "late-fee",
            str(invoice["number"]),
            "--on",
            late.isoformat(),
            "--rate-bps",
            "1200",
            "--grace-days",
            "0",
        ],
        db=db,
    )
    payload = invoke_json(["report", "late-fees", "--month", late.strftime("%Y-%m")], db=db)[1]
    assert payload["total_cents"] > 0
    assert payload["fees"][0]["invoice"] == invoice["number"]
    body = ok(["report", "late-fees", "--month", late.strftime("%Y-%m")], db=db)
    assert "in total" in body
    empty = invoke_ok(["report", "late-fees", "--month", "2020-01"], db=db)
    assert empty["total_cents"] == 0


def test_the_overdue_report_shows_the_fee_without_charging_it(yard) -> None:
    """The number the office works from is the number the charging command uses."""
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    rows = overdue_invoices(connection, today=date(2026, 6, 20), grace_days=10)
    assert len(rows) == 1
    quoted = amount_for(rows[0].outstanding, days_late=rows[0].days_late, rate_bps=1200)
    charged_fee = charge_late_fee(
        connection,
        clock,
        run.created[0].invoice_id or "",
        on=date(2026, 6, 20),
        grace_days=10,
        rate_bps=1200,
        actor="ops",
    )
    assert charged_fee.amount == quoted
    assert charged_fee.days_late == rows[0].days_late


def test_the_overdue_command_quotes_the_fee_and_writes_nothing(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    # The yard is billed on the day the command runs, so the grace period is
    # negative here: every issued invoice counts as late by that many days.
    payload = invoke_json(
        ["report", "overdue", "--grace-days", "-30", "--late-fee-bps", "1200"], db=db
    )[1]
    assert payload["late_fee_bps"] == 1200
    assert payload["late_fee_total_cents"] > 0
    after = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    assert after["total_cents"] == shown["total_cents"]


def test_the_arrears_report_adds_the_fee_per_owner(cli_yard: dict[str, object]) -> None:
    """What a sweep would take today, owner by owner, without taking it."""
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    payload = invoke_json(
        ["report", "arrears", "--as-of", late.isoformat(), "--late-fee-bps", "1200"], db=db
    )[1]
    assert payload["late_fee_total_cents"] > 0
    assert payload["owners"][0]["late_fee_today_cents"] > 0
    quiet = invoke_json(["report", "arrears", "--as-of", late.isoformat()], db=db)[1]
    assert quiet["late_fee_total_cents"] == 0
    after = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    assert after["total_cents"] == shown["total_cents"]


def test_the_report_adds_the_fees_up_per_owner(cli_yard: dict[str, object], desk_day) -> None:
    """An owner's statement is written from this total, so it has to add up."""
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    ok(
        [
            "invoice",
            "late-fee",
            str(invoice["number"]),
            "--on",
            late.isoformat(),
            "--rate-bps",
            "1200",
            "--grace-days",
            "10",
        ],
        db=db,
    )
    month = late.strftime("%Y-%m")
    listed = invoke_json(["report", "late-fees", "--month", month], db=db)[1]
    grouped = invoke_json(["report", "late-fees", "--month", month, "--by-owner"], db=db)[1]
    assert grouped["total_cents"] == listed["total_cents"]
    assert grouped["owners"][0]["fees"] == len(listed["fees"])
    body = ok(["report", "late-fees", "--month", month, "--by-owner"], db=db)
    assert "in total" in body


def test_the_statement_says_how_much_of_the_bill_is_penalty(
    cli_yard: dict[str, object], desk_day
) -> None:
    """The fee is inside the invoice's charge; the statement names it separately."""
    from pathlib import Path

    desk_day(date(2026, 5, 31))
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]
    shown = invoke_json(["invoice", "show", str(invoice["number"])], db=db)[1]
    issued = date.fromisoformat(str(shown["issued_on"]))
    late = issued + timedelta(days=40)
    desk_day(late)
    ok(
        [
            "invoice",
            "late-fee",
            str(invoice["number"]),
            "--on",
            late.isoformat(),
            "--rate-bps",
            "1200",
            "--grace-days",
            "10",
        ],
        db=db,
    )
    destination = Path(str(cli_yard["db"])).parent / "statement.csv"
    payload = invoke_json(
        [
            "export",
            "statement",
            "--owner",
            str(cli_yard["owner"]),
            "--from",
            issued.isoformat(),
            "--to",
            (late + timedelta(days=1)).isoformat(),
            "--out",
            str(destination),
        ],
        db=db,
    )[1]
    assert payload["late_fee_cents"] > 0
    assert payload["late_fees"][0]["invoice"] == invoice["number"]
    assert payload["late_fee_cents"] < payload["charged_cents"]
    assert payload["late_fee_cents"] == 1223
    assert payload["charged_cents"] == 125223


def test_a_quote_for_a_past_day_deducts_only_what_was_charged_by_then(yard) -> None:
    """A report for last Tuesday must not subtract a fee charged on Wednesday."""
    connection, clock, _ids = yard
    invoice_id = bill_contracts(connection, clock, period=MAY, actor="ops").created[0].invoice_id
    issued = date(2026, 5, 31)
    first_on, second_on = issued + timedelta(days=11), issued + timedelta(days=12)
    fee = charge_late_fee(
        connection, clock, invoice_id or "", on=second_on, grace_days=10, rate_bps=1200, actor="ops"
    )
    fees = LateFeeRepository(connection, clock)
    assert fees.totals(as_of=first_on) == {}
    assert fees.totals(as_of=second_on) == {invoice_id: fee.amount}
    assert fees.totals() == {invoice_id: fee.amount}


def test_a_waived_fee_shows_what_the_marina_actually_kept(connection, clock, billed_owner) -> None:
    """The report separates fees charged from fees kept, and the two differ by the waiver."""
    from datetime import date

    from sliphaven.domain.invoicing.late_fee import charge_late_fee, waive_late_fee
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.reports.late_fees import build_late_fee_report
    from sliphaven.periods import DateRange

    run = bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 11, 1)), actor="ops"
    )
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
    waive_late_fee(
        connection,
        clock,
        invoice_id,
        fee.amount,
        reason="the pump was down all week",
        on=date(2026, 6, 20),
        actor="ops",
    )
    found = build_late_fee_report(connection, DateRange(date(2026, 6, 1), date(2026, 7, 1)))
    assert found.total == fee.amount
    assert found.waived == fee.amount
    assert found.standing.is_zero


def test_the_waiver_report_names_what_was_given_back(connection, clock, billed_owner) -> None:
    """Every waiver carries its invoice, its owner, its money and the words used."""
    from datetime import date

    from sliphaven.domain.invoicing.late_fee import charge_late_fee, waive_late_fee
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.reports.late_fees import build_waiver_report
    from sliphaven.periods import DateRange

    run = bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 11, 1)), actor="ops"
    )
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
    waive_late_fee(
        connection,
        clock,
        invoice_id,
        fee.amount,
        reason="the pump was down all week",
        on=date(2026, 6, 20),
        actor="ops",
    )
    found = build_waiver_report(connection, DateRange(date(2026, 6, 1), date(2026, 7, 1)))
    assert len(found.rows) == 1
    row = found.rows[0]
    assert row.owner_name == "A. Fisher"
    assert row.reason == "the pump was down all week"
    assert found.total == fee.amount
    assert found.by_reason() == {"the pump was down all week": fee.amount}


def test_the_accrual_preview_says_what_a_sweep_would_charge(
    connection, clock, billed_owner
) -> None:
    """A fee charged is a conversation; a fee not charged is nothing, so the office reads first."""
    from datetime import date

    from sliphaven.domain.invoicing.late_fee import accrual_preview
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.periods import DateRange

    run = bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 11, 1)), actor="ops"
    )
    lines = accrual_preview(connection, clock, on=date(2026, 6, 15), rate_bps=1800, grace_days=0)
    assert lines
    assert lines[0].chargeable
    assert lines[0].fee.cents > 0
    assert lines[0].blocked_by == ""
    assert run.created


def test_the_waivers_can_be_read_month_by_month(connection, clock, billed_owner) -> None:
    from datetime import date

    from sliphaven.domain.invoicing.late_fee import charge_late_fee, waive_late_fee
    from sliphaven.domain.invoicing.run import bill_contracts
    from sliphaven.domain.reports.late_fees import waiver_series
    from sliphaven.periods import DateRange, month_bounds

    run = bill_contracts(
        connection, clock, period=DateRange(date(2026, 5, 1), date(2026, 11, 1)), actor="ops"
    )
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
    waive_late_fee(
        connection,
        clock,
        invoice_id,
        fee.amount,
        reason="the pump was down all week",
        on=date(2026, 6, 20),
        actor="ops",
    )
    series = waiver_series(connection, months=3, ending=month_bounds(2026, 6))
    assert [label for label, _found in series] == ["2026-04", "2026-05", "2026-06"]
    assert series[-1][1].total == fee.amount
    assert series[0][1].total.is_zero
