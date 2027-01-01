"""The berths reading far more than their own history says they should.

A heater left on and a meter failing look identical in a marina-wide total, and both are answered
the same way: look at the berth before the invoice goes out.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args


def _berth_with_history(cli_yard: dict[str, object], readings: list[tuple[str, int]]) -> str:
    """A running contract on the yard's berth, with one power reading per day given."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    for read_on, kwh in readings:
        ok(
            flags(
                "meter record",
                berth=str(cli_yard["berth"]),
                contract=contract,
                on=read_on,
                kwh=kwh,
            ),
            db=db,  # type: ignore[arg-type]
        )
    return contract


def test_a_berth_that_jumps_is_put_against_its_own_history(cli_yard: dict[str, object]) -> None:
    _berth_with_history(
        cli_yard,
        [("2026-06-01", 80), ("2026-06-08", 162), ("2026-06-15", 247), ("2026-06-22", 647)],
    )
    payload = invoke_json(["report", "power-spikes"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    spike = payload["spikes"][0]
    assert spike["kwh"] == 400
    assert spike["usual_kwh"] == 82.0
    assert spike["ratio"] == 4.88


def test_a_berth_that_reads_as_usual_is_left_alone(cli_yard: dict[str, object]) -> None:
    _berth_with_history(
        cli_yard,
        [("2026-06-01", 80), ("2026-06-08", 162), ("2026-06-15", 247), ("2026-06-22", 337)],
    )
    payload = invoke_json(["report", "power-spikes"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["checked"] == 1


def test_a_berth_with_too_little_history_is_not_judged(cli_yard: dict[str, object]) -> None:
    _berth_with_history(cli_yard, [("2026-06-01", 80), ("2026-06-08", 480)])
    payload = invoke_json(["report", "power-spikes"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0
    assert payload["checked"] == 0


def test_a_small_reading_against_a_small_median_is_not_a_story(cli_yard: dict[str, object]) -> None:
    _berth_with_history(
        cli_yard,
        [("2026-06-01", 5), ("2026-06-08", 11), ("2026-06-15", 18), ("2026-06-22", 58)],
    )
    payload = invoke_json(["report", "power-spikes"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 0


def test_the_ratio_can_be_tightened_for_a_picky_office(cli_yard: dict[str, object]) -> None:
    _berth_with_history(
        cli_yard,
        [("2026-06-01", 100), ("2026-06-08", 200), ("2026-06-15", 300), ("2026-06-22", 500)],
    )
    loose = invoke_json(["report", "power-spikes"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert loose["count"] == 0
    tight = invoke_json(["report", "power-spikes", "--ratio", "1.5"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert tight["count"] == 1
