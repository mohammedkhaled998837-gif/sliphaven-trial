"""The water column of the same pontoon clipboard as the power one.

Dock staff walk a pontoon once and write down both dials. The reading is attached to whichever
agreement held the berth that day, and a row that cannot be settled is named rather than guessed at.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args

HEADER = "berth,date,litres\n"


def _sheet(tmp_path: Path, body: str) -> Path:
    """Write a water sheet and hand back its path."""
    path = tmp_path / "water.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def _running_contract(cli_yard: dict[str, object]) -> str:
    """A contract in force on the yard's berth over June 2026."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    return contract


def test_a_row_is_attached_to_the_agreement_on_the_berth(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    contract = _running_contract(cli_yard)
    path = _sheet(tmp_path, "A1,2026-06-10,420\n")
    payload = invoke_json(["import", "water", "--file", str(path)], db=db)[1]  # type: ignore[arg-type]
    assert payload["created_count"] == 1
    readings = invoke_json(["water", "list", "--contract", contract], db=db)[1]  # type: ignore[arg-type]
    assert readings["readings"][0]["litres"] == 420


def test_the_same_sheet_run_twice_is_not_counted_twice(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    _running_contract(cli_yard)
    path = _sheet(tmp_path, "A1,2026-06-10,420\n")
    ok(["import", "water", "--file", str(path)], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["import", "water", "--file", str(path)], db=db)[1]  # type: ignore[arg-type]
    assert payload["created_count"] == 0
    assert payload["skipped"] == 1


def test_a_row_for_a_berth_nobody_was_on_is_named(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, "A2,2026-06-10,120\n")
    payload = invoke_json(
        ["import", "water", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 0
    assert "nothing was on that berth" in payload["failures"][0]["reason"]


def test_a_dry_run_records_nothing(cli_yard: dict[str, object], tmp_path: Path) -> None:
    db = cli_yard["db"]
    contract = _running_contract(cli_yard)
    path = _sheet(tmp_path, "A1,2026-06-10,420\n")
    payload = invoke_json(["import", "water", "--file", str(path), "--dry-run"], db=db)[1]  # type: ignore[arg-type]
    assert payload["created_count"] == 1
    readings = invoke_json(["water", "list", "--contract", contract], db=db)[1]  # type: ignore[arg-type]
    assert readings["readings"] == []
