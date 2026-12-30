"""The owner list as a sheet the season letter goes out from."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok


def test_the_sheet_carries_the_details_the_office_writes_to(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    destination = str(tmp_path / "owners.csv")
    payload = invoke_json(
        ["export", "owners", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["owners"] == 1
    written = Path(destination).read_text()
    assert "A. Fisher" in written
    assert "a@example.invalid" in written


def test_an_owner_folded_into_another_is_left_off_the_sheet(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(["owner", "add", "--name", "A. Fisher", "--email", "a@example.invalid"], db=db)  # type: ignore[arg-type]
    owners = invoke_json(["owner", "list"], db=db)[1]["owners"]  # type: ignore[arg-type]
    duplicate = str(owners[-1]["id"])
    ok(["owner", "merge", duplicate, "--into", str(cli_yard["owner"])], db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "owners.csv")
    payload = invoke_json(["export", "owners", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["owners"] == 1
    assert duplicate not in Path(destination).read_text()
