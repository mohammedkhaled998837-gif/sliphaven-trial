"""What a run of readings added: the figure the office bills from.

The lists show each reading and the difference it added, and the total is the last
minus the first. Both meters read the same way, because the office reads both lists
on the same morning.
"""

from __future__ import annotations

from sliphaven.domain.readings import total_used, usage_between
from tests.cli_runner import invoke_json, ok
from tests.cli_yard import live_contract


def test_the_first_reading_adds_nothing_and_the_rest_add_the_difference() -> None:
    usage = usage_between([51_000, 60_000, 60_500])
    assert [item.used for item in usage] == [None, 9_000, 500]
    assert [item.position for item in usage] == [0, 1, 2]


def test_a_total_needs_two_readings() -> None:
    assert total_used([]) == 0
    assert total_used([51_000]) == 0
    assert total_used([51_000, 60_000, 60_500]) == 9_500


def test_the_power_list_shows_what_each_reading_added(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)  # type: ignore[arg-type]
    berth = str(cli_yard["berth"])
    for day, kwh in (("2026-06-01", "51"), ("2026-06-08", "60")):
        ok(
            [
                "meter",
                "record",
                "--berth",
                berth,
                "--contract",
                contract,
                "--on",
                day,
                "--kwh",
                kwh,
            ],
            db=db,
        )
    payload = invoke_json(["meter", "list", "--contract", contract], db=db)[1]
    assert [row["used_since_previous_milli"] for row in payload["readings"]] == [None, 9_000]
    assert payload["total_used_milli"] == 9_000
    assert "used since" in ok(["meter", "list", "--contract", contract], db=db)


def test_the_water_list_shows_what_each_reading_added(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)  # type: ignore[arg-type]
    berth = str(cli_yard["berth"])
    for day, litres in (("2026-06-01", "4000"), ("2026-06-08", "4600")):
        ok(
            [
                "water",
                "record",
                "--berth",
                berth,
                "--contract",
                contract,
                "--on",
                day,
                "--litres",
                litres,
            ],
            db=db,
        )
    payload = invoke_json(["water", "list", "--contract", contract], db=db)[1]
    assert [row["used_since_previous_litres"] for row in payload["readings"]] == [None, 600]
    assert payload["total_used_litres"] == 600


def test_the_water_list_takes_a_stay_as_well_as_a_contract(cli_yard: dict[str, object]) -> None:
    """A transient stay is billed water the same way a season is."""
    db = cli_yard["db"]
    from tests.cli_runner import flags
    from tests.cli_yard import short_stay_args

    ok(flags("stay create", **short_stay_args(cli_yard)), db=db)
    stay = str(invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"])
    ok(["stay", "checkin", stay], db=db)
    berth = str(cli_yard["berth"])
    ok(
        [
            "water",
            "record",
            "--berth",
            berth,
            "--stay",
            stay,
            "--on",
            "2026-06-02",
            "--litres",
            "800",
        ],
        db=db,
    )
    payload = invoke_json(["water", "list", "--stay", stay], db=db)[1]
    assert [row["litres"] for row in payload["readings"]] == [800]
    from tests.cli_runner import invoke_streams

    status, _, errors = invoke_streams(["water", "list"], db=db)
    assert status == 2
    assert "input.invalid" in errors


def test_the_power_list_reads_one_berth_across_its_agreements(
    cli_yard: dict[str, object],
) -> None:
    """The office asks what A1 read this season, not which contract was running."""
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)  # type: ignore[arg-type]
    berth = str(cli_yard["berth"])
    ok(
        [
            "meter",
            "record",
            "--berth",
            berth,
            "--contract",
            contract,
            "--on",
            "2026-06-01",
            "--kwh",
            "40",
        ],
        db=db,
    )
    payload = invoke_json(["meter", "list", "--berth", "A1"], db=db)[1]
    assert [row["kwh_milli"] for row in payload["readings"]] == [40_000]
    from tests.cli_runner import invoke_streams

    status, _, errors = invoke_streams(["meter", "list"], db=db)
    assert status == 2
    assert "input.invalid" in errors


def test_the_two_lists_render_the_same_shape(cli_yard: dict[str, object]) -> None:
    """One function renders both, so the columns and the dashes have to match."""
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)  # type: ignore[arg-type]
    berth = str(cli_yard["berth"])
    ok(
        [
            "meter",
            "record",
            "--berth",
            berth,
            "--contract",
            contract,
            "--on",
            "2026-06-01",
            "--kwh",
            "10",
        ],
        db=db,
    )
    ok(
        [
            "water",
            "record",
            "--berth",
            berth,
            "--contract",
            contract,
            "--on",
            "2026-06-01",
            "--litres",
            "1000",
        ],
        db=db,
    )
    power = ok(["meter", "list", "--contract", contract], db=db).splitlines()[0]
    water = ok(["water", "list", "--contract", contract], db=db).splitlines()[0]
    assert "used since" in power and "used since" in water
    assert power.split()[:2] == water.split()[:2]
