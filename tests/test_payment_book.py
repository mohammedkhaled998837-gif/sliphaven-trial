"""What the desk took over a stretch of days.

The drawer is counted by day and by method, so the book has to keep both ends of the
range, add up exactly the rows it shows, and refuse a window so wide it is really a
report. These tests hold it to that.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.payment_book import book_lines, read_book
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.store.repositories.payments import PaymentRepository
from tests.cli_runner import invoke_json, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def drawer(
    connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict
) -> sqlite3.Connection:
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    payments = PaymentRepository(connection, clock)
    for amount, method, on in (
        ("100.00", "cash", date(2026, 5, 1)),
        ("250.00", "cash", date(2026, 5, 4)),
        ("300.00", "transfer", date(2026, 5, 4)),
    ):
        payments.record(
            invoice_id=invoice_id,
            amount=Money.parse(amount),
            method=method,
            received_on=on,
            reference=None,
            actor="ops",
        )
    return connection


def test_the_total_is_the_sum_of_the_rows_it_shows(drawer, clock) -> None:
    book = read_book(drawer, clock, start=date(2026, 5, 1), end=date(2026, 5, 31))
    assert len(book.payments) == 3
    assert book.total == Money.parse("650.00")
    assert sum(item.amount.cents for item in book.payments) == book.total.cents


def test_the_book_splits_by_method_for_the_paying_in_slip(drawer, clock) -> None:
    book = read_book(drawer, clock, start=date(2026, 5, 1), end=date(2026, 5, 31))
    assert book.by_method == {
        "cash": Money.parse("350.00"),
        "transfer": Money.parse("300.00"),
    }


def test_both_ends_of_the_range_are_included(drawer, clock) -> None:
    one_day = read_book(drawer, clock, start=date(2026, 5, 4), end=date(2026, 5, 4))
    assert sorted(item.amount.cents for item in one_day.payments) == [25000, 30000]
    whole = read_book(drawer, clock, start=date(2026, 5, 1), end=date(2026, 5, 31))
    assert whole.total == one_day.total + Money.parse("100.00")


def test_a_method_filter_narrows_the_book(drawer, clock) -> None:
    cash = read_book(drawer, clock, start=date(2026, 5, 1), end=date(2026, 5, 31), method="cash")
    assert cash.total == Money.parse("350.00")
    assert {item.method for item in cash.payments} == {"cash"}


def test_a_window_wider_than_a_drawer_is_refused(drawer, clock) -> None:
    with pytest.raises(ValidationError):
        read_book(drawer, clock, start=date(2024, 1, 1), end=date(2026, 1, 1))
    with pytest.raises(ValidationError):
        read_book(drawer, clock, start=date(2026, 5, 4), end=date(2026, 5, 1))


def test_the_command_prints_the_rows_and_the_total(cli_yard: dict[str, object]) -> None:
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
            "120.00",
            "--method",
            "cash",
            "--on",
            "2026-05-06",
        ],
        db=db,
    )
    payload = invoke_json(["payment", "book", "--from", "2026-05-01", "--to", "2026-05-31"], db=db)[
        1
    ]
    assert payload["count"] == 1
    assert payload["total_cents"] == 12000
    assert payload["by_method_cents"] == {"cash": 12000}
    body = ok(["payment", "book", "--from", "2026-05-01", "--to", "2026-05-31"], db=db)
    assert "total 120.00" in body
    assert "cash: 120.00" in body


def test_a_drawer_with_a_bounced_cheque_says_what_it_kept(
    drawer: sqlite3.Connection, clock: FixedClock
) -> None:
    """The paying-in slip is written from what still stands, not from what was once counted."""
    payments = PaymentRepository(drawer, clock)
    first = payments.list_between(date(2026, 5, 1), date(2026, 5, 31))[0]
    payments.reverse(first.id, on=date(2026, 5, 20), reason="the cheque bounced", actor="ops")
    book = read_book(drawer, clock, start=date(2026, 5, 1), end=date(2026, 5, 31))
    assert book.total == Money.parse("650.00")
    assert book.reversed_total == Money.parse("100.00")
    assert book.net == Money.parse("550.00")
    assert book.kept_by_method() == {
        "cash": Money.parse("250.00"),
        "transfer": Money.parse("300.00"),
    }
    printed = "\n".join(book_lines(book))
    assert "taken back 100.00" in printed
    assert "cash kept: 250.00" in printed


def test_a_drawer_with_nothing_reversed_prints_no_correction_line(
    drawer: sqlite3.Connection, clock: FixedClock
) -> None:
    book = read_book(drawer, clock, start=date(2026, 5, 1), end=date(2026, 5, 31))
    assert book.reversed_total == Money.zero()
    assert book.net == book.total
    assert "kept" not in "\n".join(book_lines(book))
