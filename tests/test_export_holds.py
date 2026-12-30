"""The holds sheet the office rings through before promising another berth."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json


def test_the_sheet_carries_each_hold_with_what_it_is_worth(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    invoke_json(
        flags("berth hold add", str(cli_yard["berth"]), for_="M. Halvorsen", days=7),
        db=db,  # type: ignore[arg-type]
    )
    destination = str(tmp_path / "holds.csv")
    payload = invoke_json(["export", "holds", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["holds"] == 1
    assert payload["worth_cents"] > 0
    written = Path(destination).read_text()
    assert "M. Halvorsen" in written
    assert "A1" in written


def test_an_empty_yard_writes_the_header_only(cli_yard: dict[str, object], tmp_path: Path) -> None:
    destination = str(tmp_path / "holds.csv")
    payload = invoke_json(
        ["export", "holds", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["holds"] == 0
    assert Path(destination).read_text().startswith("berth,class")
