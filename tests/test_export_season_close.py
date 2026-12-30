"""The closing checklist as a sheet the office ticks through."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args


def test_the_sheet_carries_the_blockers_on_each_contract(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard), deposit="500.00"), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(
        ["contract", "deposit", "take", contract, "--amount", "500.00", "--on", "2026-05-02"],
        db=db,  # type: ignore[arg-type]
    )
    destination = str(tmp_path / "close.csv")
    payload = invoke_json(
        ["export", "season-close", "--on", "2026-06-01", "--days", "200", "--out", destination],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["contracts"] == 1
    assert payload["blocked"] == 1
    written = Path(destination).read_text()
    assert "deposit still held" in written
    assert "no insurance on file" in written
