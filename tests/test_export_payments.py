"""The drawer as a file the accountant can open.

The bank statement is reconciled against this export, so every payment has to appear once
with its invoice number, its owner and its reference, and the totals have to agree with
``payment book`` for the same window.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

from tests.cli_runner import invoke_json, ok

MAY_ROWS = 2


@pytest.fixture()
def drawer(cli_yard: dict[str, object]) -> dict[str, object]:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    for amount, method, on, reference in (
        ("300.00", "cash", "2026-05-10", "desk-3"),
        ("120.00", "transfer", "2026-05-12", ""),
    ):
        ok(
            [
                "payment",
                "record",
                "--invoice",
                number,
                "--amount",
                amount,
                "--method",
                method,
                "--on",
                on,
                *(["--reference", reference] if reference else []),
            ],
            db=db,
        )
    return {"db": db, "number": number}


def test_every_payment_lands_in_the_file_once(drawer, tmp_path: Path) -> None:
    target = tmp_path / "payments.csv"
    payload = invoke_json(
        [
            "export",
            "payments",
            "--from",
            "2026-05-01",
            "--to",
            "2026-05-31",
            "--out",
            str(target),
        ],
        db=drawer["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["rows"] == MAY_ROWS
    assert payload["total_cents"] == 42000
    rows = list(csv.DictReader(target.open()))
    assert [row["amount"] for row in rows] == ["300.00", "120.00"]
    assert {row["invoice"] for row in rows} == {drawer["number"]}
    assert {row["owner"] for row in rows} == {"A. Fisher"}
    assert rows[0]["reference"] == "desk-3"


def test_the_totals_agree_with_the_drawer_book(drawer, tmp_path: Path) -> None:
    target = tmp_path / "payments.csv"
    exported = invoke_json(
        [
            "export",
            "payments",
            "--from",
            "2026-05-01",
            "--to",
            "2026-05-31",
            "--out",
            str(target),
        ],
        db=drawer["db"],  # type: ignore[arg-type]
    )[1]
    book = invoke_json(
        ["payment", "book", "--from", "2026-05-01", "--to", "2026-05-31"],
        db=drawer["db"],  # type: ignore[arg-type]
    )[1]
    assert exported["total_cents"] == book["total_cents"]
    assert exported["by_method_cents"] == book["by_method_cents"]


def test_a_method_filter_narrows_the_file(drawer, tmp_path: Path) -> None:
    target = tmp_path / "cash.csv"
    payload = invoke_json(
        [
            "export",
            "payments",
            "--from",
            "2026-05-01",
            "--to",
            "2026-05-31",
            "--method",
            "cash",
            "--out",
            str(target),
        ],
        db=drawer["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["rows"] == 1
    assert payload["total_cents"] == 30000
    assert [row["method"] for row in csv.DictReader(target.open())] == ["cash"]


def test_an_empty_window_still_writes_headers(drawer, tmp_path: Path) -> None:
    target = tmp_path / "empty.csv"
    ok(
        [
            "export",
            "payments",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
            "--out",
            str(target),
        ],
        db=drawer["db"],  # type: ignore[arg-type]
    )
    lines = target.read_text().splitlines()
    assert lines == ["received,invoice,owner,amount,method,reference"]


def test_the_refunds_of_a_month_can_be_exported(drawer, tmp_path: Path) -> None:
    db = drawer["db"]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    ok(
        [
            "payment",
            "refund",
            "--invoice",
            number,
            "--amount",
            "50.00",
            "--reason",
            "the owner paid twice",
            "--method",
            "cash",
            "--on",
            "2026-05-20",
        ],
        db=db,
    )
    out = tmp_path / "refunds.csv"
    payload = invoke_json(["export", "refunds", "--month", "2026-05", "--out", str(out)], db=db)[1]
    assert payload["rows"] == 1
    assert payload["total_cents"] == 5000
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["amount"] == "50.00"
    assert rows[0]["invoice"] == number
    assert rows[0]["refunded"] == "2026-05-20"


def test_a_month_with_nothing_back_exports_a_header_only(drawer, tmp_path: Path) -> None:
    out = tmp_path / "refunds.csv"
    payload = invoke_json(
        ["export", "refunds", "--month", "2026-05", "--out", str(out)], db=drawer["db"]
    )[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == "refunded,invoice,owner,amount,method,reason"


def test_the_waivers_of_a_month_can_be_exported(drawer, tmp_path: Path, desk_day) -> None:
    db = drawer["db"]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    shown = invoke_json(["invoice", "show", number], db=db)[1]
    late = date.fromisoformat(str(shown["issued_on"])) + timedelta(days=40)
    desk_day(late)
    month = late.strftime("%Y-%m")
    charged = invoke_json(
        [
            "invoice",
            "late-fee",
            number,
            "--on",
            late.isoformat(),
            "--grace-days",
            "0",
            "--rate-bps",
            "1800",
        ],
        db=db,
    )[1]
    assert charged["amount_cents"] > 0
    fee = f"{charged['amount_cents'] // 100}.{charged['amount_cents'] % 100:02d}"
    ok(
        [
            "invoice",
            "waive-fee",
            "--invoice",
            number,
            "--amount",
            fee,
            "--reason",
            "the pump was down",
            "--on",
            late.isoformat(),
        ],
        db=db,
    )
    out = tmp_path / "waivers.csv"
    payload = invoke_json(["export", "fee-waivers", "--month", month, "--out", str(out)], db=db)[1]
    assert payload["rows"] == 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["reason"] == "the pump was down"
    assert rows[0]["waived"] == late.isoformat()
    assert rows[0]["invoice"] == number


def test_a_reversal_sheet_carries_the_day_the_money_arrived(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    """An accountant asks how long the marina carried money it never had, so both days are there."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    invoice = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]  # type: ignore[arg-type]
    number = str(invoice["number"])
    owed = int(invoice["outstanding_cents"])
    ok(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            f"{owed / 100:.2f}",
            "--method",
            "cheque",
            "--on",
            "2026-05-04",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payment = invoke_json(["payment", "list", "--invoice", number], db=db)[1]["payments"][0]  # type: ignore[arg-type]
    ok(
        [
            "payment",
            "reverse",
            str(payment["id"]),
            "--reason",
            "the cheque bounced",
            "--on",
            "2026-05-11",
        ],
        db=db,  # type: ignore[arg-type]
    )
    out = tmp_path / "reversals.csv"
    payload = invoke_json(
        ["export", "reversals", "--month", "2026-05", "--out", str(out)],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["rows"] == 1
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["reversed"] == "2026-05-11"
    assert row["received"] == "2026-05-04"
    assert row["held_days"] == "7"
    assert row["reason"] == "the cheque bounced"
