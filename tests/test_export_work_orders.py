"""The maintenance log as a sheet for the yard and the season review."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok


def test_the_sheet_carries_each_job_with_its_site(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(["work", "add", "replace the pontoon cleat", "--berth", str(cli_yard["berth"])], db=db)  # type: ignore[arg-type]
    work = str(invoke_json(["work", "list"], db=db)[1]["orders"][0]["id"])  # type: ignore[arg-type]
    ok(["work", "assign", work, "Dockside Marine"], db=db)  # type: ignore[arg-type]
    ok(["work", "done", work, "--on", "2026-12-20", "--cost", "180.00"], db=db)  # type: ignore[arg-type]
    destination = str(tmp_path / "work.csv")
    payload = invoke_json(["export", "work-orders", "--out", destination], db=db)[1]  # type: ignore[arg-type]
    assert payload["work_orders"] == 1
    assert payload["cost_cents"] == 18000
    written = Path(destination).read_text()
    assert "A1" in written
    assert "Dockside Marine" in written
    assert "done" in written
