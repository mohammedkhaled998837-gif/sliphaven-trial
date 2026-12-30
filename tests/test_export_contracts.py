"""The season's contracts as one sheet for the yard and the accountant."""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json
from tests.cli_yard import billed_contract


def test_the_sheet_carries_each_contract_with_its_codes(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    billed_contract(cli_yard["db"], cli_yard, "2026-06")
    destination = str(tmp_path / "contracts.csv")
    payload = invoke_json(
        ["export", "contracts", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["contracts"] == 1
    written = Path(destination).read_text()
    assert "A. Fisher" in written
    assert "MED-MONTH" in written
    assert "2026-05-01" in written
    assert "active" in written


def test_an_empty_yard_writes_a_sheet_with_no_rows(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    destination = str(tmp_path / "contracts.csv")
    payload = invoke_json(
        ["export", "contracts", "--out", destination],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["contracts"] == 0
    assert Path(destination).read_text().startswith("owner,registration")
