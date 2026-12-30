"""The watchlist as a sheet the season review works from."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args


def test_the_sheet_carries_the_debt_and_the_answer(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "watchlist.csv")
    payload = invoke_json(["export", "watchlist", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["accounts"] == 1
    written = Path(destination).read_text()
    assert "A. Fisher" in written
    assert "oldest_days" in written


def test_an_empty_sheet_still_has_its_header(cli_yard: dict[str, object], tmp_path: Path) -> None:
    destination = str(tmp_path / "watchlist.csv")
    payload = invoke_json(
        ["export", "watchlist", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["accounts"] == 0
    assert Path(destination).read_text().startswith("owner,owed")
