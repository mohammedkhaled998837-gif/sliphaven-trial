"""A dock's berths coming in from the sheet the yard measured.

Typing sixty berths by hand is how a dock ends up with one at the wrong length and a boat that
cannot be placed on it. The sheet is read row by row, a bad row is named rather than guessed at, and
the same file can be run again without doubling the dock.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok

HEADER = "dock,code,class,length_m,beam_m,depth_m,power_amps,water\n"


def _sheet(tmp_path: Path, body: str) -> Path:
    """Write a berth sheet and hand back its path."""
    path = tmp_path / "berths.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def test_a_row_becomes_a_berth_on_the_dock_it_names(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, "A,B7,large,16,5.2,3.1,32,yes\n")
    payload = invoke_json(
        ["import", "berths", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 1
    berths = invoke_json(["berth", "list"], db=cli_yard["db"])[1]["berths"]  # type: ignore[arg-type]
    added = next(berth for berth in berths if berth["code"] == "B7")
    assert added["length_mm"] == 16000
    assert added["beam_mm"] == 5200
    assert added["power_amps"] == 32


def test_a_row_for_a_dock_that_is_not_there_is_named(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, "Z,B7,large,16,5.2,,,\n")
    payload = invoke_json(
        ["import", "berths", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 0
    assert payload["failures"][0]["reason"] == "no dock with the code z"
    assert payload["failures"][0]["line"] == 2


def test_a_length_that_is_not_a_number_does_not_become_a_berth(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, "A,B7,large,sixteen,5.2,,,\nA,B8,medium,12,4,,,\n")
    payload = invoke_json(
        ["import", "berths", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 1
    assert len(payload["failures"]) == 1
    assert "length_m is not a number" in payload["failures"][0]["reason"]


def test_the_same_sheet_run_twice_does_not_double_the_dock(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, "A,B7,large,16,5.2,,,\n")
    ok(["import", "berths", "--file", str(path)], db=cli_yard["db"])  # type: ignore[arg-type]
    payload = invoke_json(
        ["import", "berths", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 0
    assert payload["skipped"] == 1


def test_a_dry_run_writes_nothing(cli_yard: dict[str, object], tmp_path: Path) -> None:
    path = _sheet(tmp_path, "A,B7,large,16,5.2,,,\n")
    before = len(invoke_json(["berth", "list"], db=cli_yard["db"])[1]["berths"])  # type: ignore[arg-type]
    payload = invoke_json(
        ["import", "berths", "--file", str(path), "--dry-run"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 1
    after = len(invoke_json(["berth", "list"], db=cli_yard["db"])[1]["berths"])  # type: ignore[arg-type]
    assert after == before
