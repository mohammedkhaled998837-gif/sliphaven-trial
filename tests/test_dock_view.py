"""One dock end to end: its berths, what is on each of them, and what it bills."""

from __future__ import annotations

from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.cli_yard import billed_contract


def test_a_dock_lists_every_berth_it_holds(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(["dock", "show", "A"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["code"] == "A"
    assert payload["berths"] == 2
    assert payload["classes"] == {"large": 1, "medium": 1}
    assert payload["longest_mm"] == 16000
    assert [row["code"] for row in payload["rows"]] == ["A1", "A2"]


def test_a_berth_with_a_contract_on_it_names_the_boat(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    payload = invoke_json(["dock", "show", "A", "--on", "2026-06-15"], db=db)[1]  # type: ignore[arg-type]
    assert payload["occupied"] == 1
    taken = [row for row in payload["rows"] if row["occupant"] is not None]
    assert taken[0]["occupant"]["kind"] == "contract"
    assert taken[0]["occupant"]["vessel_name"] == "Sea Otter"
    assert taken[0]["occupant"]["owner_name"] == "A. Fisher"


def test_the_dock_answers_for_a_named_day(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-06")
    payload = invoke_json(["dock", "show", "A", "--on", "2030-06-01"], db=db)[1]  # type: ignore[arg-type]
    assert payload["occupied"] == 0
    assert payload["free"] == 2


def test_a_dock_that_is_not_there_says_so(cli_yard: dict[str, object]) -> None:
    code, out, err = invoke_streams(["dock", "show", "Z"], db=cli_yard["db"])  # type: ignore[arg-type]
    assert code != 0
    assert "no dock with that code" in out + err


def test_a_berth_out_of_service_is_counted_apart_from_a_taken_one(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    ok(["berth", "status", "A2", "out_of_service", "--dock", "A"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["dock", "show", "A"], db=db)[1]  # type: ignore[arg-type]
    assert payload["out_of_service"] == 1
    assert payload["free"] == 1
