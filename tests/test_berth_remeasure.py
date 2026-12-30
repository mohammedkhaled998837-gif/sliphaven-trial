"""A berth that was surveyed or rebuilt, and the boat that must still fit it.

The measurements change and the price the berth carries changes with them. What is refused is a
measurement that would leave a boat already on the berth outside it.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.cli_yard import billed_contract


def test_a_berth_can_be_remeasured(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(
        ["berth", "remeasure", str(cli_yard["berth"]), "--length", "14", "--depth", "3.2"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["length_mm"] == 14_000
    assert payload["depth_mm"] == 3_200
    assert payload["was_length_mm"] == 12_000
    assert payload["shrank"] is False


def test_a_berth_can_be_reclassified(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(
        ["berth", "remeasure", str(cli_yard["berth"]), "--class", "large"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["class"] == "large"


def test_a_boat_on_the_berth_keeps_it_from_shrinking(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    status, _out, errors = invoke_streams(
        ["berth", "remeasure", str(cli_yard["berth"]), "--length", "8"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "no longer fit" in errors


def test_an_empty_berth_can_shrink(cli_yard: dict[str, object]) -> None:
    payload = invoke_json(
        ["berth", "remeasure", str(cli_yard["berth"]), "--length", "9"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["length_mm"] == 9_000
    assert payload["shrank"] is True


def test_a_measurement_of_nothing_is_refused(cli_yard: dict[str, object]) -> None:
    status, _out, errors = invoke_streams(
        ["berth", "remeasure", str(cli_yard["berth"]), "--beam", "0"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "positive" in errors


def test_the_berth_list_shows_the_new_measurement(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(["berth", "remeasure", str(cli_yard["berth"]), "--length", "13"], db=db)  # type: ignore[arg-type]
    berths = invoke_json(["berth", "list"], db=db)[1]["berths"]
    assert berths[0]["length_mm"] == 13_000
