"""Two boats trading berths, because neither move can be made on its own.

The second boat is sitting on the berth the first one is being offered, so two moves in a row are
refused for the one thing the office actually needs. The swap values both berths against both boats
before it writes either, so a refusal leaves the yard exactly as it was.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import add_vessel, seasonal_args, short_stay_args


def _second_contract(
    yard: dict[str, object],
    *,
    loa: str = "11.0",
    beam: str = "3.8",
    draft: str = "1.9",
) -> dict[str, object]:
    """A second owner and boat on the big berth, with a contract of their own."""
    db = yard["db"]
    ok(["owner", "add", "--name", "B. Sander", "--email", "b@example.invalid"], db=db)  # type: ignore[arg-type]
    owner = str(invoke_json(["owner", "list"], db=db)[1]["owners"][-1]["id"])  # type: ignore[arg-type]
    add_vessel(
        db,  # type: ignore[arg-type]
        owner,
        name="Gull Wing",
        registration="US-9999",
        loa=loa,
        beam=beam,
        draft=draft,
    )
    vessel = next(
        str(item["id"])
        for item in invoke_json(["vessel", "list"], db=db)[1]["vessels"]  # type: ignore[arg-type]
        if item["registration"] == "US-9999"
    )
    ok(
        flags(
            "contract create",
            **{
                **seasonal_args(yard),
                "owner": owner,
                "vessel": vessel,
                "berth": yard["large"],
            },
        ),
        db=db,  # type: ignore[arg-type]
    )
    return {"owner": owner, "vessel": vessel}


def _contracts(db: Path) -> list[dict[str, object]]:
    """Every contract on the yard, by berth."""
    return list(invoke_json(["contract", "list"], db=db)[1]["contracts"])  # type: ignore[arg-type]


def _by_berth(db: Path) -> dict[str, str]:
    """Which contract sits on which berth, as codes."""
    berths = {
        str(item["id"]): str(item["code"])
        for item in invoke_json(["berth", "list"], db=db)[1]["berths"]
    }  # type: ignore[arg-type]
    return {str(item["id"]): berths[str(item["berth_id"])] for item in _contracts(db)}


def _two_seasonal(
    yard: dict[str, object],
    *,
    loa: str = "11.0",
    beam: str = "3.8",
    draft: str = "1.9",
) -> tuple[str, str]:
    """The two contracts the swap tests trade between, on A1 and A2."""
    db = yard["db"]
    ok(flags("contract create", **seasonal_args(yard)), db=db)  # type: ignore[arg-type]
    _second_contract(yard, loa=loa, beam=beam, draft=draft)
    first, second = (str(item["id"]) for item in _contracts(db))  # type: ignore[arg-type]
    return first, second


def test_two_boats_trade_berths_in_one_move(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first, second = _two_seasonal(cli_yard)
    payload = invoke_json(["berth", "swap", first, second], db=db)[1]  # type: ignore[arg-type]
    assert payload["first"]["took_berth_code"] == "A2"
    assert payload["second"]["took_berth_code"] == "A1"
    assert _by_berth(db) == {first: "A2", second: "A1"}  # type: ignore[arg-type]


def test_a_dry_run_leaves_both_boats_where_they_were(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first, second = _two_seasonal(cli_yard)
    payload = invoke_json(["berth", "swap", first, second, "--dry-run"], db=db)[1]  # type: ignore[arg-type]
    assert payload["dry_run"] is True
    assert _by_berth(db) == {first: "A1", second: "A2"}  # type: ignore[arg-type]


def test_a_boat_that_does_not_fit_the_other_berth_stops_the_trade(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    first, second = _two_seasonal(cli_yard, loa="15.6", beam="4.8", draft="2.2")
    status, _, error = invoke_streams(["berth", "swap", first, second], db=db)  # type: ignore[arg-type]
    assert status == 1
    assert "does not fit" in error
    assert _by_berth(db) == {first: "A1", second: "A2"}  # type: ignore[arg-type]


def test_a_contract_cannot_trade_with_itself(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first, _ = _two_seasonal(cli_yard)
    status, _, error = invoke_streams(["berth", "swap", first, first], db=db)  # type: ignore[arg-type]
    assert status == 2
    assert "with itself" in error


def test_the_trade_is_written_down_as_one_decision(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first, second = _two_seasonal(cli_yard)
    ok(["berth", "swap", first, second], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "berth-swaps", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["trades"][0]["first"]["to"] == "A2"
    assert payload["trades"][0]["second"]["to"] == "A1"


def test_the_trade_sheet_carries_both_sides(cli_yard: dict[str, object], tmp_path: object) -> None:
    db = cli_yard["db"]
    first, second = _two_seasonal(cli_yard)
    ok(["berth", "swap", first, second], db=db)  # type: ignore[arg-type]
    out = str(tmp_path) + "/trades.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "berth-swaps", "--from", "2026-12-01", "--to", "2027-01-01", "--out", out],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["trades"] == 1
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0] == "on,boat,from,to,other_boat,other_from,other_to,by"
    assert "Gull Wing" in written[1]


def _two_stays(yard: dict[str, object]) -> tuple[str, str]:
    """Two boats booked onto A1 and A2 for the same three nights."""
    db = yard["db"]
    ok(flags("stay create", **short_stay_args(yard)), db=db)  # type: ignore[arg-type]
    ok(["owner", "add", "--name", "C. Reyes", "--email", "c@example.invalid"], db=db)  # type: ignore[arg-type]
    owner = str(invoke_json(["owner", "list"], db=db)[1]["owners"][-1]["id"])  # type: ignore[arg-type]
    add_vessel(
        db, owner, name="Little Tern", registration="US-4321", loa="9.0", beam="3.0", draft="1.4"
    )  # type: ignore[arg-type]
    vessel = next(
        str(item["id"])
        for item in invoke_json(["vessel", "list"], db=db)[1]["vessels"]  # type: ignore[arg-type]
        if item["registration"] == "US-4321"
    )
    ok(
        flags(
            "stay create",
            **{
                **short_stay_args(yard),
                "owner": owner,
                "vessel": vessel,
                "berth": yard["large"],
            },
        ),
        db=db,  # type: ignore[arg-type]
    )
    first, second = (str(item["id"]) for item in invoke_json(["stay", "list"], db=db)[1]["stays"])  # type: ignore[arg-type]
    return first, second


def test_two_guests_trade_berths_in_one_move(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first, second = _two_stays(cli_yard)
    payload = invoke_json(["berth", "stay-swap", first, second], db=db)[1]  # type: ignore[arg-type]
    assert payload["first"]["took_berth_code"] == "A2"
    assert payload["second"]["took_berth_code"] == "A1"


def test_a_dry_run_leaves_the_two_bookings_alone(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first, second = _two_stays(cli_yard)
    payload = invoke_json(["berth", "stay-swap", first, second, "--dry-run"], db=db)[1]  # type: ignore[arg-type]
    assert payload["dry_run"] is True
    berths = {
        str(item["id"]): str(item["code"])
        for item in invoke_json(["berth", "list"], db=db)[1]["berths"]  # type: ignore[arg-type]
    }
    listed = {
        str(item["id"]): berths[str(item["berth_id"])]
        for item in invoke_json(["stay", "list"], db=db)[1]["stays"]  # type: ignore[arg-type]
    }
    assert listed == {first: "A1", second: "A2"}


def test_a_booking_cannot_trade_with_itself(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    first, _ = _two_stays(cli_yard)
    status, _, error = invoke_streams(["berth", "stay-swap", first, first], db=db)  # type: ignore[arg-type]
    assert status == 2
    assert "with itself" in error
