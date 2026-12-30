"""The renewal chase list as a sheet the office can work through.

The list is worked on paper and on the phone, so the sheet has to carry the money and the reasons in
the same row as the berth, and a season with nothing ending has to produce a header rather than an
empty file.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok

HEADER = "berth,owner,contract,ends_on,last_season,next_season,difference,renewal_drafted,blockers"


def _ending_soon(yard: dict[str, object]) -> str:
    """A running contract that ends inside the export window, billed once."""
    db = yard["db"]
    ok(
        flags(
            "contract create",
            owner=yard["owner"],
            vessel=yard["vessel"],
            berth=yard["berth"],
            plan="MED-MONTH",
            start="2026-06-01",
            end="2027-01-15",
        ),
        db=db,  # type: ignore[arg-type]
    )
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-07"], db=db)  # type: ignore[arg-type]
    return contract


def test_a_season_with_nothing_ending_writes_a_header(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    out = tmp_path / "renewals.csv"
    payload = invoke_json(["export", "renewals", "--out", str(out)], db=cli_yard["db"])[1]
    assert payload["rows"] == 0
    assert out.read_text().strip() == HEADER


def test_a_contract_ending_soon_lands_in_the_sheet(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    contract = _ending_soon(cli_yard)
    out = tmp_path / "renewals.csv"
    payload = invoke_json(
        ["export", "renewals", "--days", "60", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] == 1
    with out.open() as handle:
        row = next(iter(csv.DictReader(handle)))
    assert row["contract"] == contract
    assert row["berth"] == "A1"
    assert row["renewal_drafted"] == "no"
    assert float(row["difference"]) == float(row["next_season"]) - float(row["last_season"])


def test_a_row_with_a_reason_carries_no_money(cli_yard: dict[str, object], tmp_path: Path) -> None:
    """A contract that cannot be renewed is priced at nothing and says why in the row."""
    _ending_soon(cli_yard)
    out = tmp_path / "renewals.csv"
    payload = invoke_json(
        ["export", "renewals", "--days", "60", "--out", str(out)], db=cli_yard["db"]
    )[1]
    with out.open() as handle:
        rows = list(csv.DictReader(handle))
    blocked = [row for row in rows if row["blockers"]]
    assert payload["blocked_count"] == len(blocked)
    for row in blocked:
        assert row["next_season"] == "0.00"
    for row in rows:
        if not row["blockers"]:
            assert float(row["next_season"]) > 0


def test_the_window_is_what_keeps_a_contract_out(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    _ending_soon(cli_yard)
    out = tmp_path / "renewals.csv"
    payload = invoke_json(
        ["export", "renewals", "--days", "5", "--out", str(out)], db=cli_yard["db"]
    )[1]
    assert payload["rows"] == 0
    assert payload["days"] == 5
    assert payload["last_season_cents"] == 0
