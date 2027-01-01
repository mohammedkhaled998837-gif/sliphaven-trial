"""The exports the accountant asks for, through the real command line."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import database_path, flags, invoke_json, invoke_ok, ok
from tests.cli_yard import live_contract, sent_on_the_first


def test_invoices_export_as_csv(cli_yard: dict[str, object], tmp_path: Path) -> None:
    live_contract(database_path(cli_yard), cli_yard)
    ok(["invoice", "run", "--month", "2026-05"], db=cli_yard)
    target = tmp_path / "invoices.csv"
    payload = invoke_ok(
        ["export", "invoices", "--month", "2026-05", "--out", str(target)], db=cli_yard
    )
    assert payload["rows"] == 1
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("number,subject_kind")
    assert "INV-2026-0001" in lines[1]


def test_an_owner_statement_exports_with_a_running_balance(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    live_contract(database_path(cli_yard), cli_yard)
    invoice = invoke_json(["invoice", "run", "--month", "2026-05"], db=cli_yard)[1]["invoiced"][0][
        "invoice_id"
    ]
    sent_on_the_first(database_path(cli_yard))
    ok(
        flags(
            "payment record", invoice=invoice, amount="240.00", method="transfer", on="2026-05-12"
        ),
        db=cli_yard,
    )
    target = tmp_path / "statement.csv"
    # The statement is dated by transaction date, so the window must contain the
    # day the invoice was issued and the day the payment was received.
    payload = invoke_ok(
        flags(
            "export statement",
            owner=cli_yard["owner"],
            from_="2026-01-01",
            to="2027-01-01",
            out=str(target),
        ),
        db=cli_yard,
    )
    assert payload["charged_cents"] == 124000
    assert payload["paid_cents"] == 24000
    assert payload["balance_cents"] == 100000
    assert len(target.read_text(encoding="utf-8").splitlines()) == 3


def test_importing_a_spreadsheet_with_a_bad_row_answers_partially(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    spreadsheet = tmp_path / "owners.csv"
    spreadsheet.write_text("name,email\nA. Fisher,\n,Broken\nB. Owner,\n", encoding="utf-8")
    status, payload = invoke_json(["import", "owners", "--file", str(spreadsheet)], db=cli_yard)
    assert status == 1
    # A. Fisher is already on file from the fixture, so that row is skipped.
    assert payload["created_count"] == 1
    assert payload["skipped"] == 1
    assert payload["failures"][0]["line"] == 3
    status, payload = invoke_json(
        ["import", "owners", "--file", str(spreadsheet), "--dry-run"], db=cli_yard
    )
    assert status == 1
    assert payload["created_count"] == 0


def test_an_owner_account_reads_charges_payments_and_deposits(cli_yard: dict[str, object]) -> None:
    """The account an owner asks for: what was billed, what was paid, what is held."""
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
        ["report", "account", "A. Fisher", "--from", "2026-01-01", "--to", "2026-12-31"],
        db=db,
    )[1]
    assert payload["charged_cents"] == 124000
    assert payload["settled_cents"] == 30000
    assert payload["balance_cents"] == 94000
    assert payload["written_off_cents"] == 0
    descriptions = [entry["description"] for entry in payload["entries"]]
    assert any(text.startswith("invoice for") for text in descriptions)
    assert any(text.startswith("paid by") for text in descriptions)


def test_an_owner_account_counts_a_refund_against_the_owner(cli_yard: dict[str, object]) -> None:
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
            "600.00",
            "--method",
            "transfer",
            "--on",
            "2026-05-03",
        ],
        db=db,
    )
    invoke_json(
        [
            "payment",
            "refund",
            "--invoice",
            number,
            "--amount",
            "100.00",
            "--reason",
            "overpaid by the owner",
            "--on",
            "2026-05-04",
        ],
        db=db,
    )
    payload = invoke_json(
        ["report", "account", "A. Fisher", "--from", "2026-01-01", "--to", "2026-12-31"],
        db=db,
    )[1]
    assert payload["settled_cents"] == 60000
    assert payload["charged_cents"] == 134000
    assert payload["balance_cents"] == 74000
    assert any("refunded by" in entry["description"] for entry in payload["entries"])


def test_an_owner_account_shows_the_deposit_it_holds(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import live_contract

    db = cli_yard["db"]
    contract_id = live_contract(db, cli_yard, deposit="500.00")  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract_id, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,
    )
    payload = invoke_json(
        ["report", "account", "A. Fisher", "--from", "2026-01-01", "--to", "2026-12-31"],
        db=db,
    )[1]
    assert payload["deposit_held_cents"] == 50000
    body = ok(
        ["report", "account", "A. Fisher", "--from", "2026-01-01", "--to", "2026-12-31"],
        db=db,
    )
    assert "on deposit" in body


def test_an_owner_account_carries_the_balance_forward(cli_yard: dict[str, object]) -> None:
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
    later = invoke_json(
        ["report", "account", "A. Fisher", "--from", "2026-06-01", "--to", "2026-12-31"],
        db=db,
    )[1]
    # Both the May bill and the May payment precede June.
    assert later["charged_cents"] == 0
    assert later["opening_cents"] == 94000
    assert later["closing_cents"] == 94000


def test_an_owner_account_exports_as_csv(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    target = tmp_path / "account.csv"
    payload = invoke_ok(
        [
            "export",
            "account",
            "A. Fisher",
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
            "--out",
            str(target),
        ],
        db=db,
    )
    assert payload["closing_cents"] == 124000
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("date,reference,what,charge,settled,deposit,balance")
    assert lines[-1].endswith("0.00")
    assert any("invoice for" in line for line in lines)


def test_one_berth_account_excludes_the_owners_other_berth(
    cli_yard: dict[str, object],
) -> None:
    """A contract account is that contract's bills, not the owner's whole book."""
    from tests.cli_yard import live_contract

    db = cli_yard["db"]
    first = live_contract(db, cli_yard)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-05"], db=db)
    payload = invoke_json(
        ["report", "contract-account", first, "--from", "2026-01-01", "--to", "2026-12-31"],
        db=db,
    )[1]
    assert payload["contract_id"] == first
    assert payload["owner"] == "A. Fisher"
    assert payload["charged_cents"] == 124000
    assert payload["closing_cents"] == 124000
    assert all(entry["reference"] != "" for entry in payload["entries"])


def test_one_berth_account_shows_the_deposit_taken_for_it(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import live_contract

    db = cli_yard["db"]
    contract_id = live_contract(db, cli_yard, deposit="500.00")  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract_id, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,
    )
    payload = invoke_json(
        [
            "report",
            "contract-account",
            contract_id,
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
        ],
        db=db,
    )[1]
    assert payload["deposit_held_cents"] == 50000


def test_the_aged_sheet_exports_by_owner_and_by_dock(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    owners_file = tmp_path / "owners.csv"
    by_owner = invoke_ok(["export", "aged", "--month", "2026-12", "--out", str(owners_file)], db=db)
    assert by_owner["rows"] == 1
    assert by_owner["owed_cents"] == 124000
    lines = owners_file.read_text().splitlines()
    assert lines[0] == "owner,0-30,31-60,61-90,90+,owed"
    assert lines[1].startswith("A. Fisher,")
    docks_file = tmp_path / "docks.csv"
    by_dock = invoke_ok(
        ["export", "aged", "--month", "2026-12", "--by", "dock", "--out", str(docks_file)],
        db=db,
    )
    assert by_dock["split"] == "dock"
    assert docks_file.read_text().splitlines()[0] == "dock,0-30,31-60,61-90,90+,owed"


def test_the_month_summary_exports_one_row_per_month(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    """The sheet an owner reads at a year end: billed, collected, owed, cash, deposits, revenue."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    target = tmp_path / "trends.csv"
    payload = invoke_ok(["export", "trends", "--months", "3", "--out", str(target)], db=db)
    assert payload["rows"] == 3
    lines = target.read_text().splitlines()
    assert lines[0] == ("month,billed,collected,still_owed,cash,receivable,deposits_held,revenue")
    last = lines[-1].split(",")
    assert last[5] == "1240.00"
    assert last[7] == "1240.00"


def test_one_owner_can_be_read_month_by_month(cli_yard: dict[str, object]) -> None:
    """An owner asking whether their account is getting better wants their own row by month."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "owner-trend", "A. Fisher", "--months", "3"], db=db)[1]
    assert [row["month"] for row in payload["months"]] == ["2026-10", "2026-11", "2026-12"]
    last = payload["months"][-1]
    assert last["charged_cents"] == 0
    assert last["opening_cents"] == 124000
    assert last["closing_cents"] == 124000


def test_one_owner_series_exports_as_csv(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    target = tmp_path / "owner-trend.csv"
    payload = invoke_ok(
        [
            "export",
            "owner-trend",
            "A. Fisher",
            "--months",
            "3",
            "--out",
            str(target),
        ],
        db=db,
    )
    assert payload["rows"] == 3
    assert payload["closing_cents"] == 124000
    lines = target.read_text().splitlines()
    assert lines[0] == "month,brought_forward,charged,settled,owed,deposit_held"
    assert lines[-1].startswith("2026-12,")


def test_a_desk_day_exports_as_csv(cli_yard: dict[str, object], tmp_path: Path) -> None:
    target = tmp_path / "desk-day.csv"
    payload = invoke_ok(["export", "desk-day", "--out", str(target)], db=cli_yard["db"])
    assert payload["rows"] >= 5
    lines = target.read_text().splitlines()
    assert lines[0] == "where,amount"
    assert any(line.startswith("held for owners,") for line in lines)


def test_a_charge_typed_on_shows_on_the_account_without_moving_it(
    cli_yard: dict[str, object],
) -> None:
    """The account explains a charge on the day it was typed, without counting it twice."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    invoke_json(
        [
            "invoice",
            "charge",
            "--invoice",
            number,
            "--kind",
            "berth",
            "--description",
            "cleat repair at C4",
            "--amount",
            "120.00",
        ],
        db=db,
    )
    payload = invoke_json(
        ["report", "account", "A. Fisher", "--from", "2026-01-01", "--to", "2026-12-31"],
        db=db,
    )[1]
    described = [entry["description"] for entry in payload["entries"]]
    assert any(text.startswith("charge typed on") for text in described)
    noted = next(
        entry for entry in payload["entries"] if entry["description"].startswith("charge typed on")
    )
    assert noted["charge_cents"] == 0
    assert payload["charged_cents"] == 136000
