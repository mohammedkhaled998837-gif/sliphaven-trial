"""The yard's berth list as a sheet the dockmaster prints."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok


def test_the_sheet_carries_each_berth_with_its_dock(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    destination = str(tmp_path / "berths.csv")
    payload = invoke_json(
        ["export", "berths", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["berths"] == 2
    assert payload["in_service"] == 2
    written = Path(destination).read_text()
    assert ",A1," in written
    assert "12.00" in written
    assert "in_service" in written


def test_a_berth_out_of_service_says_so_and_is_not_counted_in_service(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(["berth", "status", "A2", "out_of_service", "--dock", "A"], db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "berths.csv")
    payload = invoke_json(["export", "berths", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["berths"] == 2
    assert payload["in_service"] == 1
    assert "out_of_service" in Path(destination).read_text()
