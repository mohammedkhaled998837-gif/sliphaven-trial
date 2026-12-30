"""The boat list as a sheet: dimensions and the owner beside each hull."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json


def test_the_sheet_carries_each_boat_with_its_owner_and_size(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    destination = str(tmp_path / "vessels.csv")
    payload = invoke_json(
        ["export", "vessels", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["vessels"] == 1
    written = Path(destination).read_text()
    assert "Sea Otter" in written
    assert "A. Fisher" in written
    assert "11.50" in written


def test_the_owner_column_is_the_name_not_the_id(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    destination = str(tmp_path / "vessels.csv")
    invoke_json(["export", "vessels", "--out", destination], db=cli_yard["db"])  # type: ignore[arg-type]
    header, row = Path(destination).read_text().splitlines()[:2]
    assert header.split(",")[2] == "owner"
    assert str(cli_yard["owner"]) not in row
