"""What the month gave away, as a sheet the season review reads beside the revenue."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok
from tests.cli_yard import billed_contract


def test_the_sheet_carries_the_months_and_the_totals(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "invoice",
            "credit",
            "--invoice",
            number,
            "--amount",
            "40.00",
            "--reason",
            "power read wrong",
            "--on",
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    destination = str(tmp_path / "leakage.csv")
    payload = invoke_json(
        ["export", "leakage", "--month", "2026-06", "--out", destination],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["total_cents"] == 4000
    assert payload["billed_cents"] > 0
    written = Path(destination).read_text()
    assert "2026-06,40.00" in written
    assert "the month's share" in written


def test_a_quiet_month_writes_the_figure_as_zero(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    destination = str(tmp_path / "leakage.csv")
    payload = invoke_json(
        ["export", "leakage", "--month", "2026-06", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["total_cents"] == 0
    assert "0.000" in Path(destination).read_text()
