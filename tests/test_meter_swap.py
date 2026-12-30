"""The day a berth changed meter in the middle of a season.

The closing reading on the old meter and the opening reading on the new one are the only record that
the month was split, so the closing figure is written as a reading against whatever is signed on the
berth that day.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import seasonal_args


def _live_contract(yard: dict[str, object]) -> str:
    """A contract on the medium berth, running through the summer."""
    db = yard["db"]
    ok(flags("contract create", **seasonal_args(yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    return contract


def test_a_change_closes_the_old_meter_against_the_contract(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract = _live_contract(cli_yard)
    payload = invoke_json(
        [
            "meter",
            "swap",
            "A1",
            "--on",
            "2026-07-15",
            "--old-serial",
            "M-1001",
            "--new-serial",
            "M-2200",
            "--closing",
            "412",
            "--opening",
            "0",
            "--reason",
            "the old one stopped counting",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["closing_kwh"] == 412
    assert payload["billed_to"] == contract
    assert payload["reading"] is not None
    history = invoke_json(["meter", "swaps", "A1"], db=db)[1]  # type: ignore[arg-type]
    assert [item["new_serial"] for item in history["swaps"]] == ["M-2200"]


def test_a_berth_with_nobody_on_it_still_records_the_change(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    payload = invoke_json(
        [
            "meter",
            "swap",
            "A1",
            "--on",
            "2026-07-15",
            "--old-serial",
            "M-1001",
            "--new-serial",
            "M-2200",
            "--closing",
            "88",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["reading"] is None
    assert payload["billed_to"] is None


def test_two_changes_on_one_day_are_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first = ["meter", "swap", "A1", "--on", "2026-07-15", "--old-serial", "M-1001"]
    ok([*first, "--new-serial", "M-2200", "--closing", "120"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        [*first, "--new-serial", "M-3300", "--closing", "0"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "already changed meter" in error


def test_the_same_serial_cannot_come_back(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    status, _, error = invoke_streams(
        [
            "meter",
            "swap",
            "A1",
            "--on",
            "2026-07-15",
            "--old-serial",
            "M-1001",
            "--new-serial",
            "m-1001",
            "--closing",
            "10",
        ],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "serial of its own" in error


def test_the_report_names_every_change_in_a_window(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    ok(
        [
            "meter",
            "swap",
            "A1",
            "--on",
            "2026-07-15",
            "--old-serial",
            "M-1001",
            "--new-serial",
            "M-2200",
            "--closing",
            "412",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "meter-swaps", "--from", "2026-07-01", "--to", "2026-08-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["closed_kwh"] == 412
    assert payload["swaps"][0]["berth_code"] == "A1"


def test_a_window_with_nothing_in_it_says_so(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    payload = invoke_json(
        ["report", "meter-swaps", "--from", "2026-01-01", "--to", "2026-02-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 0
    assert payload["swaps"] == []


def test_the_sheet_carries_both_serials_and_the_readings(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    ok(
        [
            "meter",
            "swap",
            "A1",
            "--on",
            "2026-07-15",
            "--old-serial",
            "M-1001",
            "--new-serial",
            "M-2200",
            "--closing",
            "412",
            "--reason",
            "stopped counting",
        ],
        db=db,  # type: ignore[arg-type]
    )
    out = str(tmp_path) + "/swaps.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "meter-swaps", "--from", "2026-07-01", "--to", "2026-08-01", "--out", out],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["changes"] == 1
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0].startswith("on,berth,old_serial")
    assert "M-2200" in written[1]
