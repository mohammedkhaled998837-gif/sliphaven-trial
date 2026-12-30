"""The books as a file the accountant rebuilds the trial balance from."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import billed_contract


def test_the_sheet_carries_every_posting_with_its_memo(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    billed_contract(cli_yard["db"], cli_yard, "2026-06")
    destination = str(tmp_path / "ledger.csv")
    payload = invoke_json(
        ["export", "ledger", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["entries"] > 0
    assert payload["debits_cents"] == payload["credits_cents"]
    assert payload["balanced"] is True
    written = Path(destination).read_text()
    assert "receivable" in written
    assert "berth_revenue" in written


def test_the_window_leaves_out_the_days_outside_it(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    destination = str(tmp_path / "ledger.csv")
    payload = invoke_json(
        [
            "export",
            "ledger",
            "--since",
            "2020-01-01",
            "--until",
            "2020-12-31",
            "--out",
            destination,
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["entries"] == 0
    assert payload["balanced"] is True


def test_a_deposit_movement_is_in_the_books_the_accountant_reads(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(
        flags(
            "contract create",
            **{
                "owner": str(cli_yard["owner"]),
                "vessel": str(cli_yard["vessel"]),
                "berth": str(cli_yard["berth"]),
                "plan": "MED-MONTH",
                "start": "2026-05-01",
                "end": "2026-11-01",
                "deposit": "400.00",
            },
        ),
        db=db,
    )  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "deposit", "take", contract, "--amount", "400.00", "--on", "2026-05-02"], db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "ledger.csv")
    invoke_json(["export", "ledger", "--out", destination], db=db)  # type: ignore[arg-type]
    written = Path(destination).read_text()
    assert "customer_deposits" in written
    assert "cash" in written
