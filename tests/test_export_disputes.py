"""Queried invoices as the sheet the office answers from.

A query stops the late fee and the reminders, so the export is the list of money sitting still. It
has to carry the reason in the owner's words and the day the query was raised, and it has to be
able to leave the answered ones out.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json, ok

HEADER = "invoice,owner,raised,lifted,days_open,outstanding,reason"


def _disputed(yard: dict[str, object], *, number: str, reason: str = "the pump was down") -> None:
    ok(
        [
            "invoice",
            "dispute",
            number,
            "--reason",
            reason,
            "--on",
            "2026-05-20",
        ],
        db=yard["db"],  # type: ignore[arg-type]
    )


def test_a_month_with_no_queries_writes_a_header(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "disputes.csv"
    payload = invoke_json(
        ["export", "disputes", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER


def test_a_queried_invoice_lands_in_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])
    _disputed(cli_yard, number=number)
    out = tmp_path / "disputes.csv"
    payload = invoke_json(["export", "disputes", "--month", "2026-05", "--out", str(out)], db=db)[1]
    assert payload["rows"] == 1
    assert payload["outstanding_cents"] > 0
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["invoice"] == number
    assert row["reason"] == "the pump was down"
    assert row["raised"] == "2026-05-20"
    assert row["lifted"] == ""
    assert int(row["days_open"]) >= 0


def test_an_answered_query_leaves_the_open_only_sheet(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])
    _disputed(cli_yard, number=number)
    ok(
        [
            "invoice",
            "resolve",
            number,
            "--note",
            "the pump was down all week",
            "--on",
            "2026-05-25",
        ],
        db=db,
    )
    out = tmp_path / "disputes.csv"
    open_only = invoke_json(
        ["export", "disputes", "--month", "2026-05", "--open-only", "--out", str(out)], db=db
    )[1]
    assert open_only["rows"] == 0
    assert out.read_text().strip() == HEADER
    everything = invoke_json(
        ["export", "disputes", "--month", "2026-05", "--out", str(out)], db=db
    )[1]
    assert everything["rows"] == 1
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["lifted"] == "2026-05-25"


def test_an_unanswered_query_still_appears_in_a_later_month(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    """A query nobody answered is still waiting, so a later window carries it too."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])
    _disputed(cli_yard, number=number)
    out = tmp_path / "disputes.csv"
    payload = invoke_json(["export", "disputes", "--month", "2026-09", "--out", str(out)], db=db)[1]
    assert payload["rows"] == 1
    assert payload["period"]
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["invoice"] == number
    assert int(row["days_open"]) > 0
