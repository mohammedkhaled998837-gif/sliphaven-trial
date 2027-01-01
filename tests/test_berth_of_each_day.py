"""A berth is taken by the boat that lay on it that day, and until that boat has left."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from tests.cli_runner import flags, invoke_json, invoke_ok, invoke_streams, ok
from tests.cli_yard import add_vessel, billed_contract, live_contract, short_stay_args


def berth_days(yard, start: str, end: str) -> dict[str, int]:
    args = flags("report occupancy", from_=start, to=end)
    rows = invoke_ok(args, db=yard)["berths"]
    return {row["berth"]: row["occupied_days"] for row in rows if row["occupied_days"]}


@pytest.fixture()
def codes(cli_yard) -> tuple[str, str]:
    """The berth every story starts on, and the empty one beside it."""
    found = {row["id"]: row["code"] for row in invoke_ok(["berth", "list"], db=cli_yard)["berths"]}
    return found.get(cli_yard["berth"], cli_yard["berth"]), found.get(
        cli_yard["large"], cli_yard["large"]
    )


def test_past_months_keep_the_berth_the_boat_lay_on(
    cli_yard, codes, desk_day: Callable[[date], None]
) -> None:
    old, new = codes
    desk_day(date(2026, 5, 1))
    contract = live_contract(cli_yard["db"], cli_yard)
    desk_day(date(2026, 6, 10))
    questions = (
        flags("report gaps", from_="2026-05-01", to="2026-06-01"),
        flags("report unread", month="2026-05"),
        flags("report meter-gap", on="2026-05-31"),
    )
    before = [invoke_json(args, db=cli_yard) for args in questions]
    ok(flags("contract move", contract, berth=new), db=cli_yard)

    assert berth_days(cli_yard, "2026-05-01", "2026-06-01") == {old: 31}
    assert berth_days(cli_yard, "2026-06-01", "2026-07-01") == {old: 9, new: 21}
    assert [invoke_json(args, db=cli_yard) for args in questions] == before
    for berth in (old, new):
        history = invoke_ok(["report", "berth-history", berth], db=cli_yard)
        assert contract in str(history), berth
    assert "no findings" in ok(["db", "verify"], db=cli_yard)


@pytest.fixture()
def overdue(cli_yard, desk_day: Callable[[date], None]) -> str:
    """A visitor booked for 1 to 4 June who is still there on the 5th."""
    desk_day(date(2026, 6, 1))
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    stay = str(invoke_ok(["stay", "list"], db=cli_yard)["stays"][0]["id"])
    ok(["stay", "checkin", stay], db=cli_yard)
    desk_day(date(2026, 6, 5))
    return stay


def test_an_overdue_boat_keeps_its_berth_until_it_leaves(cli_yard, codes, overdue: str) -> None:
    berth, _ = codes
    board = invoke_ok(["report", "day", "--on", "2026-06-05"], db=cli_yard)
    assert [stay["id"] for stay in board["in_house"]] == [overdue]
    assert berth not in board["free_tonight"]
    free = ok(flags("berth free", from_="2026-06-05", to="2026-06-07"), db=cli_yard)
    assert f"\n{berth} " not in free

    other = add_vessel(cli_yard["db"], cli_yard["owner"], name="Gull", registration="US-2")
    booking = {**short_stay_args(cli_yard), "vessel": other}
    booking |= {"arrival": "2026-06-05", "departure": "2026-06-07"}
    ok(flags("stay create", **booking), db=cli_yard)
    waiting = next(
        str(stay["id"])
        for stay in invoke_ok(["stay", "list"], db=cli_yard)["stays"]
        if stay["id"] != overdue
    )
    status, _, error = invoke_streams(["stay", "checkin", waiting], db=cli_yard)
    assert status == 1
    assert "Sea Otter was due out on 2026-06-04 and is still there" in error
    assert f"sliphaven stay checkout {overdue} --on 2026-06-05" in error

    ok(["stay", "checkout", overdue, "--on", "2026-06-05"], db=cli_yard)
    ok(["stay", "checkin", waiting], db=cli_yard)


def test_a_season_that_starts_today_waits_for_the_overdue_boat(cli_yard, overdue: str) -> None:
    other = add_vessel(cli_yard["db"], cli_yard["owner"], name="Gull", registration="US-2")
    season = {
        "owner": cli_yard["owner"],
        "vessel": other,
        "berth": cli_yard["berth"],
        "plan": "MED-MONTH",
        "end": "2026-11-01",
    }
    for start in ("2026-06-05", "2026-06-06"):
        ok(flags("contract create", **season, start=start), db=cli_yard)
    contracts = {
        row["start"]: str(row["id"])
        for row in invoke_ok(["contract", "list"], db=cli_yard)["contracts"]
    }
    status, _, error = invoke_streams(
        ["contract", "activate", contracts["2026-06-05"]], db=cli_yard
    )
    assert status == 1 and overdue in error
    ok(["contract", "activate", contracts["2026-06-06"]], db=cli_yard)


@pytest.fixture()
def may_bill(cli_yard, desk_day: Callable[[date], None]) -> str:
    desk_day(date(2026, 5, 31))
    billed_contract(cli_yard["db"], cli_yard, "2026-05")
    desk_day(date(2026, 6, 3))
    return "INV-2026-0001"


def received(yard) -> int:
    return len(invoke_ok(["payment", "list", "--invoice", "INV-2026-0001"], db=yard)["payments"])


@pytest.mark.parametrize("command", ["import payments --file", "payment import --from-file"])
def test_the_same_bank_file_twice_books_each_payment_once(
    cli_yard, may_bill: str, tmp_path: Path, command: str
) -> None:
    sheet = tmp_path / "bank.csv"
    day = "received_on" if command.startswith("payment") else "date"
    head = f"invoice,amount,method,{day},reference\n"
    row = f"{may_bill},300.00,transfer,2026-06-02,TRF 88123 {may_bill}\n"
    args = [*command.split(), str(sheet)]
    sheet.write_text(head + row, encoding="utf-8")
    ok(args, db=cli_yard)
    assert "already on file" in ok([*args, "--dry-run"], db=cli_yard)
    assert "already on file" in ok(args, db=cli_yard)
    assert received(cli_yard) == 1

    sheet.write_text(head + row + row, encoding="utf-8")
    ok(args, db=cli_yard)
    assert received(cli_yard) == 2, "the second equal row is a second payment"
    ok(args, db=cli_yard)
    assert received(cli_yard) == 2


def test_a_reversed_payment_can_arrive_again(cli_yard, may_bill: str, tmp_path: Path) -> None:
    sheet = tmp_path / "bank.csv"
    sheet.write_text(
        "invoice,amount,method,received_on,reference\n"
        f"{may_bill},300.00,transfer,2026-06-02,TRF 88123\n",
        encoding="utf-8",
    )
    args = ["payment", "import", "--from-file", str(sheet)]
    ok(args, db=cli_yard)
    payment = invoke_ok(["payment", "list", "--invoice", may_bill], db=cli_yard)["payments"][0][
        "id"
    ]
    ok(flags("payment reverse", payment, reason="bounced"), db=cli_yard)
    ok(args, db=cli_yard)
    assert received(cli_yard) == 2


def test_the_same_payment_by_hand_is_asked_about(cli_yard, may_bill: str) -> None:
    args = flags(
        "payment record",
        invoice=may_bill,
        amount="300.00",
        method="transfer",
        on="2026-06-02",
        reference="TRF 88123",
    )
    ok(args, db=cli_yard)
    status, _, error = invoke_streams(args, db=cli_yard)
    assert status != 0 and "--again" in error
    ok([*args, "--again"], db=cli_yard)
    assert received(cli_yard) == 2


def test_days_a_berth_is_only_closed_have_their_own_column(
    cli_yard, codes, desk_day: Callable[[date], None]
) -> None:
    berth, other = codes
    desk_day(date(2026, 6, 1))
    ok(flags("stay create", **short_stay_args(cli_yard)), db=cli_yard)
    week = {"start": "2026-06-01", "end": "2026-06-06", "reason": "painting"}
    ok(flags("closure add", berth=berth, **week), db=cli_yard)
    ok(flags("closure add", berth=other, **week), db=cli_yard)
    args = flags("report occupancy", from_="2026-06-01", to="2026-06-11")
    found = {row["berth"]: row for row in invoke_ok(args, db=cli_yard)["berths"]}
    days = {code: (found[code]["occupied_days"], found[code]["closed_days"]) for code in codes}
    assert days == {berth: (5, 2), other: (5, 5)}, "the visitor was there for three nights"


@pytest.mark.parametrize(
    ("command", "sheet"),
    [
        (
            "payment import",
            "invoice,amount,method,received_on,reference\nINV-2026-0001,300.00,transfer,"
            "2026-06-02,René Lünd\n",
        ),
        (
            "invoice charges",
            "invoice,kind,description,amount\nINV-2026-0001,adjustment,Câble for René,12.00\n",
        ),
    ],
)
def test_a_sheet_that_excel_saved_is_read(
    cli_yard, may_bill: str, tmp_path: Path, command: str, sheet: str
) -> None:
    path = tmp_path / "sheet.csv"
    args = [*command.split(), "--from-file", str(path), "--dry-run"]
    path.write_bytes(sheet.encode("utf-8-sig"))
    assert "Ren\u00e9" in ok(args, db=cli_yard)

    path.write_bytes(sheet.encode("cp1252"))
    status, _, error = invoke_streams(args, db=cli_yard)
    assert status != 0 and "save it as CSV UTF-8" in error

    path.write_text(sheet.replace("amount", "sum"), encoding="utf-8")
    status, _, error = invoke_streams(args, db=cli_yard)
    assert status != 0 and "missing a column: amount" in error
