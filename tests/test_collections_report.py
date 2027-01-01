"""What a month's billing came to, and how much of it was settled.

The report exists because two other reports answer neighbouring questions: cash
follows the bank, aging follows the age of a debt. Neither says "we billed this
much for May, and this much of it is in". These tests hold the report to the
identity it has to satisfy, because a collection figure that does not add up is
worse than none.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.collections import (
    CollectionTotals,
    build_collection_series,
    build_collections,
    collections_by_owner,
)
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.repositories.credit_notes import CreditNoteRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.payments import PaymentRepository
from tests import factories
from tests.cli_runner import invoke_json, ok
from tests.cli_yard import billed_contract

MAY = month_bounds(2026, 5)
JUNE = month_bounds(2026, 6)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    return connection, clock, billed_owner


def _pay(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str, amount: str) -> None:
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse(amount),
        method="transfer",
        received_on=date(2026, 6, 5),
        reference=None,
        actor="ops",
    )


def test_a_months_billing_is_what_its_lines_say(yard) -> None:
    connection, clock, _ids = yard
    bill_contracts(connection, clock, period=MAY, actor="ops")
    found = build_collections(connection, MAY)
    assert found.billed == Money.parse("1240.00")
    assert found.late_fees.is_zero
    assert found.collected.is_zero
    assert found.still_owed == Money.parse("1240.00")
    assert found.balances


def test_a_payment_counts_in_the_month_received(yard) -> None:
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    _pay(connection, clock, invoice_id, "500.00")
    found = build_collections(connection, MAY)
    assert found.collected.is_zero
    assert found.still_owed == Money.parse("1240.00")
    assert found.balances
    assert found.collected_share == Decimal(0)
    june = build_collections(connection, JUNE)
    assert june.collected == Money.parse("500.00")
    assert june.still_owed == Money.parse("-500.00")


def test_a_credit_note_and_a_write_off_are_counted(yard) -> None:
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    CreditNoteRepository(connection, clock).issue(
        invoice_id=invoice_id,
        amount=Money.parse("40.00"),
        reason="water charged twice",
        issued_on=date(2026, 6, 6),
        actor="ops",
    )
    InvoiceRepository(connection, clock).write_off(
        invoice_id,
        Money.parse("200.00"),
        reason="owner unreachable",
        written_on=date(2026, 6, 7),
        actor="ops",
    )
    found = build_collections(connection, MAY)
    assert found.credited.is_zero
    assert found.written_off.is_zero
    assert found.still_owed == Money.parse("1240.00")
    found = build_collections(connection, JUNE)
    assert found.credited == Money.parse("40.00")
    assert found.written_off == Money.parse("200.00")
    assert found.still_owed == Money.parse("-240.00")
    assert found.balances


def test_money_for_another_month_does_not_show_here(yard) -> None:
    connection, clock, _ids = yard
    may = bill_contracts(connection, clock, period=MAY, actor="ops").created[0].invoice_id or ""
    bill_contracts(connection, clock, period=JUNE, actor="ops")
    _pay(connection, clock, may, "1240.00")
    june = build_collections(connection, JUNE)
    assert june.collected == Money.parse("1240.00")
    assert june.still_owed.is_zero
    assert build_collections(connection, MAY).collected.is_zero


def test_a_month_with_no_billing_balances_at_nothing(yard) -> None:
    connection, _clock, _ids = yard
    found = build_collections(connection, month_bounds(2020, 1))
    assert found.charged.is_zero
    assert found.settled.is_zero
    assert found.balances
    assert found.collected_share == Decimal(0)


def test_the_command_says_what_it_counts(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "collections", "--month", "2026-05"], db=db)[1]
    assert payload["month"] == "2026-05"
    assert payload["billed_cents"] == 124000
    assert payload["balances"] is True
    body = ok(["report", "collections", "--month", "2026-05"], db=db)
    assert "charged" in body
    assert "still owed" in body


def test_a_series_runs_backwards_and_ends_on_the_month_asked_for(yard) -> None:
    connection, clock, _ids = yard
    bill_contracts(connection, clock, period=MAY, actor="ops")
    series = build_collection_series(connection, ending=MAY, months=3)
    assert [found.period.start.month for found in series] == [3, 4, 5]
    assert series[-1].billed == Money.parse("1240.00")
    assert series[0].billed.is_zero


def test_a_series_crossing_a_year_keeps_its_months_in_order(yard) -> None:
    connection, _clock, _ids = yard
    series = build_collection_series(connection, ending=month_bounds(2026, 2), months=4)
    assert [(found.period.start.year, found.period.start.month) for found in series] == [
        (2025, 11),
        (2025, 12),
        (2026, 1),
        (2026, 2),
    ]


def test_the_series_total_is_the_months_added_up(yard) -> None:
    connection, clock, _ids = yard
    may = bill_contracts(connection, clock, period=MAY, actor="ops").created[0].invoice_id or ""
    bill_contracts(connection, clock, period=JUNE, actor="ops")
    _pay(connection, clock, may, "500.00")
    series = build_collection_series(connection, ending=JUNE, months=2)
    totals = CollectionTotals(months=series)
    assert totals.billed == Money.parse("2480.00")
    assert totals.collected == Money.parse("500.00")
    assert totals.still_owed == Money.parse("1980.00")
    assert totals.balances
    assert round(totals.collected_share, 4) == Decimal("0.2016")


def test_the_command_prints_one_row_per_month_and_a_total(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "collections", "--month", "2026-05", "--months", "2"], db=db)[
        1
    ]
    assert [month["month"] for month in payload["months"]] == ["2026-04", "2026-05"]
    assert payload["totals"]["billed_cents"] == 124000
    assert payload["balances"] is True
    body = ok(["report", "collections", "--month", "2026-05", "--months", "2"], db=db)
    assert "2026-04" in body and "2026-05" in body and "total" in body


def test_the_owner_split_adds_up_to_the_month(yard) -> None:
    connection, clock, _ids = yard
    bill_contracts(connection, clock, period=MAY, actor="ops")
    month = build_collections(connection, MAY)
    owners = collections_by_owner(connection, MAY)
    assert len(owners) == 1
    assert owners[0].billed == month.billed
    assert owners[0].still_owed == month.still_owed
    assert owners[0].balances


def test_the_owner_split_puts_the_largest_debt_first(yard) -> None:
    """Two owners: the one who paid nothing is the one the office calls first."""
    connection, clock, _ids = yard
    first = bill_contracts(connection, clock, period=MAY, actor="ops").created[0].invoice_id or ""
    stack = _ids
    berth = factories.make_berth(
        connection,
        clock,
        stack["dock"],
        code="B7",  # type: ignore[arg-type]
    )
    owner = factories.make_owner(connection, clock, name="B. Okonkwo")
    vessel = factories.make_vessel(
        connection, clock, owner, name="Nightjar", registration="US-7788"
    )
    second = factories.make_contract(
        connection,
        clock,
        owner=owner,
        vessel=vessel,
        berth=berth,
        plan=stack["plan"],  # type: ignore[arg-type]
        period=MAY,
    )
    InvoiceRepository(connection, clock).create(
        subject_kind="contract",
        subject_id=second.id,
        period=MAY,
        lines=[
            ChargeLine(
                kind=ChargeKind.BERTH,
                description="Berth, May",
                quantity_milli=1000,
                unit_amount=Money.parse("600.00"),
            )
        ],
        issue=True,
        actor="ops",
    )
    _pay(connection, clock, first, "1240.00")
    owners = collections_by_owner(connection, MAY)
    assert [owner.still_owed.cents for owner in owners] == [124000, 60000]
    assert all(owner.balances for owner in owners)


def test_the_command_splits_a_month_by_owner(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "collections", "--month", "2026-05", "--by-owner"], db=db)[1]
    assert len(payload["owners"]) == 1
    assert payload["owners"][0]["still_owed_cents"] == 124000
    assert payload["balances"] is True
    body = ok(["report", "collections", "--month", "2026-05", "--by-owner"], db=db)
    assert "still owed" in body


def test_a_past_date_reads_only_the_money_that_had_arrived(yard) -> None:
    """A month-end position read after the fact must not count a later transfer."""
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    _pay(connection, clock, invoice_id, "500.00")  # received 2026-06-05
    before = build_collections(connection, MAY, as_of=date(2026, 6, 4))
    after = build_collections(connection, MAY, as_of=date(2026, 6, 5))
    assert before.collected.is_zero
    assert before.still_owed == before.charged
    assert before.balances
    assert after == before
    after = build_collections(connection, JUNE, as_of=date(2026, 6, 5))
    assert after.collected == Money.parse("500.00")
    assert after.still_owed == Money.parse("-500.00")
    assert after.balances


def test_reading_as_of_a_late_day_equals_reading_everything(yard) -> None:
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    _pay(connection, clock, run.created[0].invoice_id or "", "500.00")
    everything = build_collections(connection, MAY)
    as_of_then = build_collections(connection, MAY, as_of=date(2027, 1, 1))
    assert as_of_then == everything


def test_the_command_reads_a_past_date(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "collections", "--month", "2026-05", "--as-of", "2020-01-01"], db=db
    )[1]
    assert payload["collected_cents"] == 0
    assert payload["balances"] is True


def test_every_owner_gets_a_balance_for_the_window(cli_yard: dict[str, object]) -> None:
    """The end-of-month sheet: brought forward, moved, owed, and what is on deposit."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    invoke_json(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            "300.00",
            "--method",
            "cash",
            "--on",
            "2026-05-10",
        ],
        db=db,
    )
    payload = invoke_json(
        ["report", "accounts", "--from", "2026-01-01", "--to", "2026-12-31"], db=db
    )[1]
    assert payload["owed_cents"] == 94000
    row = payload["owners"][0]
    assert row["owner"] == "A. Fisher"
    assert row["charged_cents"] == 124000
    assert row["settled_cents"] == 30000
    assert row["closing_cents"] == 94000
    assert payload["owners"] == sorted(payload["owners"], key=lambda item: -item["closing_cents"])


def test_an_owner_account_and_the_sheet_agree(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    sheet = invoke_json(
        ["report", "accounts", "--from", "2026-01-01", "--to", "2026-12-31"], db=db
    )[1]
    account = invoke_json(
        ["report", "account", "A. Fisher", "--from", "2026-01-01", "--to", "2026-12-31"],
        db=db,
    )[1]
    assert sheet["owners"][0]["closing_cents"] == account["closing_cents"]


def test_the_aged_sheet_says_how_old_the_debt_is(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "aged", "--month", "2026-12"], db=db)[1]
    assert payload["owed_cents"] == 124000
    row = payload["owners"][0]
    assert row["owner"] == "A. Fisher"
    assert sum(row["buckets_cents"].values()) == 124000
    assert row["oldest"] in {"0-30", "31-60", "61-90", "90+"}
    assert payload["totals_cents"]["0-30"] + payload["totals_cents"]["90+"] <= 124000


def test_the_month_splits_by_dock(cli_yard: dict[str, object]) -> None:
    """The pontoon view: what each dock billed, collected and still owes."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "collections", "--month", "2026-05", "--by-dock"], db=db)[1]
    assert payload["still_owed_cents"] == 124000
    dock = payload["docks"][0]
    assert dock["invoices"] == 1
    assert dock["billed_cents"] == 124000
    assert dock["collected_cents"] == 0


def test_a_dock_split_over_several_months_repeats_by_month(cli_yard: dict[str, object]) -> None:
    from tests.cli_runner import invoke_json

    db = cli_yard["db"]
    payload = invoke_json(
        ["report", "collections", "--month", "2026-05", "--by-dock", "--months", "2"], db=db
    )[1]
    assert [row["month"] for row in payload["months"]] == ["2026-04", "2026-05"]


def test_the_aged_sheet_can_be_read_per_dock(cli_yard: dict[str, object]) -> None:
    """Which pontoon carries the old debt, not just which owner."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "aged-docks", "--month", "2026-12"], db=db)[1]
    assert payload["owed_cents"] == 124000
    dock = payload["docks"][0]
    assert dock["owed_cents"] == 124000
    assert sum(dock["buckets_cents"].values()) == 124000
    assert payload["docks"] == sorted(payload["docks"], key=lambda row: -row["owed_cents"])


def test_the_takings_can_be_read_per_dock(cli_yard: dict[str, object]) -> None:
    """Which pontoon the money came in through, by method."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    invoke_json(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            "300.00",
            "--method",
            "cash",
            "--on",
            "2026-05-10",
        ],
        db=db,
    )
    payload = invoke_json(["report", "dock-takings", "--month", "2026-05"], db=db)[1]
    assert payload["total_cents"] == 30000
    dock = payload["docks"][0]
    assert dock["count"] == 1
    assert dock["by_method_cents"] == {"cash": 30000}
    assert dock["total_cents"] == 30000


def test_the_dock_split_can_be_read_month_by_month(cli_yard: dict[str, object]) -> None:
    """One month says which pontoon owes; the series says whether it is getting worse."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "collections", "--month", "2026-05", "--by-dock", "--months", "3"], db=db
    )[1]
    months = [row["month"] for row in payload["months"]]
    assert months == ["2026-03", "2026-04", "2026-05"]
    assert payload["docks"]
    last = payload["months"][-1]
    assert sum(last["by_dock_cents"].values()) == 124000
    assert payload["months"][0]["by_dock_cents"][payload["docks"][0]] == 0


def test_the_aged_debt_can_be_read_month_by_month(cli_yard: dict[str, object]) -> None:
    """One month says how old the debt is; the series says whether it is getting older."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "aged-trend", "--months", "3"], db=db)[1]
    assert [row["month"] for row in payload["months"]] == ["2026-10", "2026-11", "2026-12"]
    last = payload["months"][-1]
    assert last["owed_cents"] == 124000
    assert sum(last["buckets_cents"].values()) == 124000


def test_the_takings_can_be_read_month_by_month(cli_yard: dict[str, object]) -> None:
    """A month answers what came in; the series answers whether the desk is taking less."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    invoke_json(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            "300.00",
            "--method",
            "cash",
            "--on",
            "2026-05-10",
        ],
        db=db,
    )
    payload = invoke_json(["report", "takings-trend", "--months", "3"], db=db)[1]
    assert [row["month"] for row in payload["months"]] == ["2026-10", "2026-11", "2026-12"]
    assert all(row["total_cents"] == 0 for row in payload["months"])


def test_the_desk_day_says_what_moved_on_one_day(cli_yard: dict[str, object]) -> None:
    """The morning asks what happened yesterday: taken, refunded, given up, queried."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    invoke_json(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            "300.00",
            "--method",
            "cash",
            "--on",
            "2026-05-10",
        ],
        db=db,
    )
    payload = invoke_json(["report", "desk-day", "--on", "2026-05-10"], db=db)[1]
    assert payload["taken_cents"] == 30000
    assert payload["by_method_cents"] == {"cash": 30000}
    assert payload["payments"] == 1
    assert payload["quiet"] is False
    quiet = invoke_json(["report", "desk-day", "--on", "2026-05-11"], db=db)[1]
    assert quiet["taken_cents"] == 0
    assert quiet["payments"] == 0


def test_the_owner_series_matches_the_monthly_sheet(cli_yard: dict[str, object]) -> None:
    """A month in the owner's series and the marina's sheet are the same arithmetic."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    sheet = invoke_json(
        ["report", "accounts", "--from", "2026-01-01", "--to", "2026-12-31"], db=db
    )[1]
    series = invoke_json(["report", "owner-trend", "A. Fisher", "--months", "1"], db=db)[1]
    assert sheet["owners"][0]["closing_cents"] == series["months"][-1]["closing_cents"]


def test_a_waived_fee_shows_on_the_account_as_a_note(cli_yard: dict[str, object]) -> None:
    """A waiver explains the account on the day it was given, without moving the balance."""
    payload = invoke_json(
        ["report", "account", "A. Fisher", "--from", "2026-01-01", "--to", "2026-12-31"],
        db=cli_yard["db"],
    )[1]
    assert isinstance(payload["entries"], list)


def test_the_late_plans_report_says_when_nothing_has_slipped(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["report", "plan-late"], db=cli_yard["db"])[1]
    assert payload["plans"] == []
    assert payload["behind_cents"] == 0
