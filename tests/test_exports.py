"""CSV exports and the owner statement behind them."""

from __future__ import annotations

import csv
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from sliphaven.cli.csvout import write_csv
from sliphaven.domain.reports.statement import DepositMovement, build_statement
from sliphaven.errors import StorageError, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Invoice, Payment
from sliphaven.spec.enums import InvoiceStatus


def invoice(
    number: str, total: str, paid: str = "0.00", issued: date = date(2026, 5, 1)
) -> Invoice:
    return Invoice(
        id=f"inv_{number}",
        number=number,
        subject_kind="contract",
        subject_id="ctr_1",
        period=DateRange(date(2026, 5, 1), date(2026, 6, 1)),
        status=InvoiceStatus.ISSUED,
        issued_on=issued,
        total=Money.parse(total),
        paid=Money.parse(paid),
        credited=Money.zero(),
        created_at="2026-05-01T00:00:00+00:00",
    )


def payment(amount: str, on: date = date(2026, 5, 10)) -> Payment:
    return Payment(
        id=f"pay_{on.isoformat()}",
        invoice_id="inv_INV-1",
        amount=Money.parse(amount),
        method="transfer",
        received_on=on,
        reference=None,
        created_at="2026-05-10T00:00:00+00:00",
    )


def test_statement_pairs_charges_with_payments_and_runs_a_balance() -> None:
    statement = build_statement(
        "own_1",
        [invoice("INV-1", "1200.00")],
        [payment("200.00")],
        start=date(2026, 5, 1),
        end=date(2026, 6, 1),
    )
    assert statement.charged == Money.parse("1200.00")
    assert statement.paid == Money.parse("200.00")
    assert statement.balance == Money.parse("1000.00")
    assert [entry.reference for entry in statement.entries] == ["INV-1", "INV-1"]
    assert statement.running_balances() == [Money.parse("1200.00"), Money.parse("1000.00")]


def test_a_statement_window_excludes_what_happened_outside_it() -> None:
    statement = build_statement(
        "own_1",
        [invoice("INV-1", "1200.00", issued=date(2026, 4, 1))],
        [],
        start=date(2026, 5, 1),
        end=date(2026, 6, 1),
    )
    assert statement.entries == ()
    assert statement.balance == Money.zero()


def test_a_statement_window_must_run_forwards() -> None:
    with pytest.raises(ValidationError):
        build_statement("own_1", [], [], start=date(2026, 6, 1), end=date(2026, 5, 1))


def test_csv_writes_a_header_and_one_line_per_row(tmp_path: Path) -> None:
    target = tmp_path / "out.csv"
    written = write_csv(target, ["a", "b"], [["1", "two"], ["3", "four"]])
    assert written == 2
    rows = list(csv.reader(target.read_text(encoding="utf-8").splitlines()))
    assert rows == [["a", "b"], ["1", "two"], ["3", "four"]]
    assert oct(target.stat().st_mode & 0o777) == "0o600"


def test_csv_quotes_what_needs_quoting(tmp_path: Path) -> None:
    target = tmp_path / "out.csv"
    write_csv(target, ["note"], [['said "hello", twice']])
    rows = list(csv.reader(target.read_text(encoding="utf-8").splitlines()))
    assert rows[1] == ['said "hello", twice']


def test_csv_refuses_a_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        write_csv(tmp_path / "absent" / "out.csv", ["a"], [])


def test_a_statement_shows_the_deposit_the_owner_paid() -> None:
    statement = build_statement(
        "own_1",
        [invoice("INV-1", "1200.00")],
        [payment("200.00")],
        start=date(2026, 5, 1),
        end=date(2027, 1, 1),
        deposits=[
            DepositMovement(date(2026, 5, 1), "ctr_1", "received", Money.parse("500.00")),
            DepositMovement(date(2026, 11, 1), "ctr_1", "refunded", Money.parse("200.00")),
        ],
    )
    assert statement.deposit_held == Money.parse("300.00")
    # Sorted by date then reference: the invoice and its payment share a day and a
    # reference, the deposit names the contract, and the refund is in November.
    assert [entry.kind for entry in statement.entries] == [
        "invoice",
        "deposit",
        "payment",
        "refund",
    ]
    assert statement.balance == Money.parse("1000.00")


def test_a_deposit_outside_the_window_is_no_line_but_stays_held() -> None:
    statement = build_statement(
        "own_1",
        [],
        [],
        start=date(2026, 6, 1),
        end=date(2026, 7, 1),
        deposits=[
            DepositMovement(date(2026, 5, 1), "ctr_1", "received", Money.parse("500.00")),
            DepositMovement(date(2026, 5, 9), "ctr_1", "refunded", Money.parse("120.00")),
            DepositMovement(date(2026, 7, 1), "ctr_1", "received", Money.parse("70.00")),
        ],
    )
    assert statement.entries == ()
    assert statement.deposit_held == Money.parse("380.00")


def test_the_collections_export_writes_one_row_per_owner(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    """The accountant's file has to carry the same figures the report prints."""
    from tests.cli_runner import invoke_json, ok
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    target = tmp_path / "collections.csv"
    body = ok(
        ["export", "collections", "--month", "2026-05", "--out", str(target)],
        db=db,
    )
    assert "1 row(s) written" in body
    rows = list(csv.DictReader(target.open(encoding="utf-8")))
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-05"
    assert rows[0]["owner"] == "A. Fisher"
    assert rows[0]["billed"] == "1240.00"
    assert rows[0]["still_owed"] == "1240.00"
    payload = invoke_json(
        ["export", "collections", "--month", "2026-05", "--out", str(tmp_path / "again.csv")],
        db=db,
    )[1]
    assert payload["rows"] == 1
    assert payload["path"].endswith("again.csv")


def test_the_collections_export_of_an_empty_month_has_only_headers(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    from tests.cli_runner import invoke_json

    db = cli_yard["db"]
    target = tmp_path / "empty.csv"
    payload = invoke_json(
        ["export", "collections", "--month", "2020-01", "--out", str(target)], db=db
    )[1]
    assert payload["rows"] == 0
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines == ["month,owner,billed,late_fees,collected,credited,written_off,still_owed"]


def test_the_collections_export_can_read_a_past_day(
    cli_yard: dict[str, object], tmp_path: Path, desk_day: Callable[[date], None]
) -> None:
    """The file has to follow the report's as-of rule, not just the report's columns."""
    from tests.cli_runner import flags, invoke_json, ok
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    desk_day(date(2026, 5, 31))
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    desk_day(date(2026, 6, 10))
    ok(
        flags(
            "payment record",
            invoice=number,
            amount="1240.00",
            method="transfer",
            on="2026-05-31",
        ),
        db=db,
    )

    def exported(day: str) -> list[dict[str, str]]:
        target = tmp_path / f"{day}.csv"
        command = ["export", "collections", "--month", "2026-05", "--as-of", day]
        ok([*command, "--out", str(target)], db=db)
        return list(csv.DictReader(target.open(encoding="utf-8")))

    assert exported("2026-05-30") == []
    (row,) = exported("2026-05-31")
    assert (row["collected"], row["still_owed"]) == ("1240.00", "0.00")
