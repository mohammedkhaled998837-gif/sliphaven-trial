"""The transient book as one sheet for the office and the yard."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import short_stay_args


def test_the_sheet_carries_each_stay_with_its_nights(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(flags("stay create", **short_stay_args(cli_yard)), db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "stays.csv")
    payload = invoke_json(["export", "stays", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["stays"] == 1
    written = Path(destination).read_text()
    assert "2026-06-01" in written
    assert "Sea Otter" in written
    assert ",3," in written


def test_a_liveaboard_stay_says_so_on_the_sheet(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    args = short_stay_args(cli_yard)
    args["liveaboard"] = True
    ok(flags("stay create", **args), db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "stays.csv")
    invoke_json(["export", "stays", "--out", destination], db=db)  # type: ignore[arg-type]
    assert ",yes," in Path(destination).read_text()
