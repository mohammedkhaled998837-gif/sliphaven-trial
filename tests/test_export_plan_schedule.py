"""A payment plan's schedule as the sheet the office sends an owner.

An owner asking what they owe and when wants the schedule rather than a balance, so the sheet
carries the day, the amount, whether it was met and what is left after each instalment.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json, ok

HEADER = "ordinal,due_on,amount,met,still_due,cumulative"


def _planned(cli_yard: dict[str, object]) -> str:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])
    ok(
        [
            "payment",
            "plan",
            "create",
            "--invoice",
            number,
            "--instalments",
            "3",
            "--every-days",
            "30",
            "--reason",
            "owner asked to split it over the summer",
            "--on",
            "2026-06-01",
        ],
        db=db,  # type: ignore[arg-type]
    )
    return number


def test_a_plan_is_written_instalment_by_instalment(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    number = _planned(cli_yard)
    out = tmp_path / "plan.csv"
    payload = invoke_json(
        ["export", "plan-schedule", number, "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert [row["ordinal"] for row in rows] == [str(index) for index in range(1, len(rows) + 1)]
    assert all(row["due_on"] for row in rows)
    assert out.read_text().splitlines()[0] == HEADER


def test_an_invoice_with_no_plan_is_refused(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_yard import billed_contract

    billed_contract(cli_yard["db"], cli_yard, "2026-05")  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=cli_yard["db"])[1]["invoices"][0]["number"])
    out = tmp_path / "plan.csv"
    status, _payload = invoke_json(
        ["export", "plan-schedule", number, "--out", str(out)], db=cli_yard["db"]
    )
    assert status != 0
    assert not out.exists()
