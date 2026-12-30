"""Next season's prices coming in from the sheet the office already keeps.

A row naming a plan that is not on file is refused rather than created, and a dry run writes
nothing.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok


def _sheet(tmp_path: Path, *rows: str) -> Path:
    path = tmp_path / "tariffs.csv"
    path.write_text("code,amount,effective_from\n" + "\n".join(rows) + "\n")
    return path


def test_a_row_revises_the_plan_it_names(cli_yard: dict[str, object], tmp_path: Path) -> None:
    sheet = _sheet(tmp_path, "MED-NIGHT,85.00,2026-12-01")
    payload = invoke_json(
        ["import", "tariffs", "--file", str(sheet)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created"] == ["MED-NIGHT"]
    plans = invoke_json(["plan", "list"], db=cli_yard["db"])[1]["plans"]  # type: ignore[arg-type]
    assert any(str(plan.get("amount_cents")) == "8500" for plan in plans)


def test_a_row_for_a_plan_that_does_not_exist_is_refused(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    sheet = _sheet(tmp_path, "NOPE-1,85.00,2026-12-01")
    payload = invoke_json(
        ["import", "tariffs", "--file", str(sheet)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created"] == []
    assert payload["failures"][0]["code"] == "input.not_found"


def test_a_dry_run_revises_nothing(cli_yard: dict[str, object], tmp_path: Path) -> None:
    db = cli_yard["db"]
    before = invoke_json(["plan", "list"], db=db)[1]["plans"]  # type: ignore[arg-type]
    sheet = _sheet(tmp_path, "MED-NIGHT,85.00,2026-12-01")
    ok(["import", "tariffs", "--file", str(sheet), "--dry-run"], db=db)  # type: ignore[arg-type]
    after = invoke_json(["plan", "list"], db=db)[1]["plans"]  # type: ignore[arg-type]
    assert len(after) == len(before)


def test_an_amount_that_is_not_money_is_refused(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    sheet = _sheet(tmp_path, "MED-NIGHT,not-a-price,2026-12-01")
    payload = invoke_json(
        ["import", "tariffs", "--file", str(sheet)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["failures"]
    assert payload["failures"][0]["line"] == 2
