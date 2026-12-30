"""What each berth earned against what it cost, as the sheet a winter is planned from.

A berth whose work cost more than it billed is the row the office argues about, so the sheet has to
carry the bill, the work and the net together.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import invoke_json

HEADER = "dock,berth,billed,jobs,cost,net,cost_share"


def test_every_berth_is_on_the_sheet(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "cost.csv"
    payload = invoke_json(
        ["export", "cost-per-berth", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] >= 1
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    assert {row["berth"] for row in rows}
    assert all(int(row["jobs"]) >= 0 for row in rows)


def test_the_net_is_the_bill_less_the_work(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_runner import ok

    ok(
        [
            "work",
            "add",
            "replace the cleat",
            "--berth",
            str(cli_yard["berth"]),
            "--contractor",
            "Dockside Marine",
            "--estimate",
            "120.00",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    job = str(invoke_json(["work", "list", "--open"], db=cli_yard["db"])[1]["orders"][0]["id"])
    ok(["work", "done", job, "--cost", "150.00"], db=cli_yard["db"])  # type: ignore[arg-type]
    out = tmp_path / "cost.csv"
    payload = invoke_json(
        ["export", "cost-per-berth", "--month", "2026-12", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["cost_cents"] == 15000
    with out.open() as handle:
        rows = {row["berth"]: row for row in csv.DictReader(handle)}
    assert rows["A1"]["cost"] == "150.00"
    assert float(rows["A1"]["net"]) == float(rows["A1"]["billed"]) - 150.0


def test_the_header_is_written(cli_yard: dict[str, object], tmp_path: Path) -> None:
    out = tmp_path / "cost.csv"
    invoke_json(
        ["export", "cost-per-berth", "--month", "2026-05", "--out", str(out)], db=cli_yard["db"]
    )
    assert out.read_text().splitlines()[0] == HEADER
