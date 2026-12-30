"""A season's contracts coming in from the sheet the office already keeps.

The rows are resolved against what is already on file, so a typo is a named row rather than a second
owner with half a season on it.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import invoke_json, ok

HEADER = "owner,registration,dock,berth,plan,start,end\n"


def _sheet(tmp_path: Path, body: str) -> Path:
    """Write a contract sheet and hand back its path."""
    path = tmp_path / "contracts.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def _body(cli_yard: dict[str, object], **overrides: str) -> str:
    """One good row for the yard's owner and boat, with any column replaced."""
    row = {
        "owner": "a@example.invalid",
        "registration": "ABC-123",
        "dock": "A",
        "berth": "A1",
        "plan": "MED-MONTH",
        "start": "2026-05-01",
        "end": "2026-11-01",
    }
    row.update(overrides)
    return ",".join(row[column] for column in row) + "\n"


def _registration(cli_yard: dict[str, object]) -> str:
    """The registration the fixture boat was given."""
    vessels = invoke_json(["vessel", "list"], db=cli_yard["db"])[1]["vessels"]  # type: ignore[arg-type]
    return str(vessels[0]["registration"])


def test_a_row_becomes_a_contract_for_the_owner_and_boat_it_names(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, _body(cli_yard, registration=_registration(cli_yard)))
    payload = invoke_json(
        ["import", "contracts", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 1
    contract = invoke_json(["contract", "list"], db=cli_yard["db"])[1]["contracts"][0]  # type: ignore[arg-type]
    assert contract["start"] == "2026-05-01"
    assert contract["season"] == "summer"


def test_the_sheet_can_put_the_imported_season_in_force(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, _body(cli_yard, registration=_registration(cli_yard)))
    ok(
        ["import", "contracts", "--file", str(path), "--activate"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    contract = invoke_json(["contract", "list"], db=cli_yard["db"])[1]["contracts"][0]  # type: ignore[arg-type]
    assert contract["status"] == "active"


def test_a_row_for_an_owner_who_is_not_on_file_is_named(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(tmp_path, _body(cli_yard, owner="nobody@example.invalid"))
    payload = invoke_json(
        ["import", "contracts", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 0
    assert payload["failures"][0]["reason"].startswith("no owner on file")


def test_a_boat_that_belongs_to_someone_else_is_refused(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    ok(["owner", "add", "--name", "B. Okonkwo", "--email", "b@example.invalid"], db=cli_yard["db"])  # type: ignore[arg-type]
    path = _sheet(
        tmp_path,
        _body(cli_yard, owner="b@example.invalid", registration=_registration(cli_yard)),
    )
    payload = invoke_json(
        ["import", "contracts", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 0
    assert "belongs to another owner" in payload["failures"][0]["reason"]


def test_a_season_that_ends_before_it_starts_is_refused(
    cli_yard: dict[str, object], tmp_path: Path
) -> None:
    path = _sheet(
        tmp_path,
        _body(cli_yard, registration=_registration(cli_yard), start="2026-11-01", end="2026-05-01"),
    )
    payload = invoke_json(
        ["import", "contracts", "--file", str(path)],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["created_count"] == 0
    assert payload["failures"][0]["reason"] == "a contract has to end after it starts"
