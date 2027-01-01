"""One marina, built through the real command line.

Both billing and operational tests need the same starting point: a marina with a
dock, a berth of each size, an owner, a vessel and the two tariffs the pricing
rules read. Building it once here keeps a change to the command surface in one
place instead of one copy per test module.
"""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

from tests.cli_runner import flags, invoke_json, ok


def build_yard(db: Path, *, large_berth: bool = True) -> dict[str, object]:
    """Create the marina and return the ids the tests need.

    ``large_berth`` adds a second berth for the tests that need two sizes; the
    billing tests keep one so an occupancy figure means one berth in use.
    """
    ok(["marina", "setup", "--name", "Harbour Point"], db=db)
    _docks_and_berths(db, large_berth=large_berth)
    _owner_and_vessel(db)
    _tariffs(db)
    berths = invoke_json(["berth", "list"], db=db)[1]["berths"]
    return {
        "db": db,
        "owner": _only(invoke_json(["owner", "list"], db=db), "owners"),
        "vessel": _only(invoke_json(["vessel", "list"], db=db), "vessels"),
        "berth": next(berth["id"] for berth in berths if berth["code"] == "A1"),
        "large": next((berth["id"] for berth in berths if berth["code"] == "A2"), None),
    }


def _docks_and_berths(db: Path, *, large_berth: bool) -> None:
    """The dock and the one or two berths every fixture starts with."""
    ok(["dock", "add", "--code", "A", "--name", "North"], db=db)
    ok(
        [
            "berth",
            "add",
            "--dock",
            "A",
            "--code",
            "A1",
            "--class",
            "medium",
            "--length",
            "12",
            "--beam",
            "4.2",
            "--depth",
            "2.5",
            "--power",
            "32",
        ],
        db=db,
    )
    if large_berth:
        ok(
            [
                "berth",
                "add",
                "--dock",
                "A",
                "--code",
                "A2",
                "--class",
                "large",
                "--length",
                "16",
                "--beam",
                "5",
                "--depth",
                "3",
            ],
            db=db,
        )


def _owner_and_vessel(db: Path) -> None:
    """One owner and one boat, which is what every billing test bills."""
    ok(["owner", "add", "--name", "A. Fisher", "--email", "a@example.invalid"], db=db)
    ok(
        [
            "vessel",
            "add",
            "--owner",
            _only(invoke_json(["owner", "list"], db=db), "owners"),
            "--name",
            "Sea Otter",
            "--registration",
            "US-1234",
            "--loa",
            "11.5",
            "--beam",
            "3.6",
            "--draft",
            "1.8",
            "--type",
            "sail",
        ],
        db=db,
    )


def _tariffs(db: Path) -> None:
    """A monthly tariff with tiers and a nightly one with water, both from January."""
    ok(
        [
            "plan",
            "add",
            "--code",
            "MED-MONTH",
            "--class",
            "medium",
            "--season",
            "summer",
            "--unit",
            "month",
            "--amount",
            "1240.00",
            "--effective-from",
            "2026-01-01",
            "--tier",
            "100:25",
            "--tier",
            "open:30",
        ],
        db=db,
    )
    ok(
        [
            "plan",
            "add",
            "--code",
            "MED-NIGHT",
            "--class",
            "medium",
            "--season",
            "summer",
            "--unit",
            "night",
            "--amount",
            "75.00",
            "--water",
            "3.00",
            "--effective-from",
            "2026-01-01",
        ],
        db=db,
    )


def _only(result: tuple[int, dict] | dict, key: str) -> str:
    """The id of the single record in one list, for a fixture that made one."""
    payload = result[1] if isinstance(result, tuple) else result
    records = payload[key]
    assert isinstance(records, list) and len(records) == 1, records
    return str(records[0]["id"])


def add_vessel(
    db: Path,
    owner_id: str,
    *,
    name: str = "Sea Otter",
    registration: str = "US-1234",
    loa: str = "11.5",
    beam: str = "3.6",
    draft: str = "1.8",
    kind: str = "sail",
) -> str:
    """Add a vessel for an owner and return its id."""
    ok(
        flags(
            "vessel add",
            owner=owner_id,
            name=name,
            registration=registration,
            loa=loa,
            beam=beam,
            draft=draft,
            type=kind,
        ),
        db=db,
    )
    return str(invoke_json(["vessel", "list"], db=db)[1]["vessels"][-1]["id"])


def seasonal_args(yard: dict[str, object]) -> dict[str, object]:
    """The arguments a summer contract always takes in this module."""
    return {
        "owner": yard["owner"],
        "vessel": yard["vessel"],
        "berth": yard["berth"],
        "plan": "MED-MONTH",
        "start": "2026-05-01",
        "end": "2026-11-01",
    }


def live_contract(db: Path, yard: dict[str, object], **extra: object) -> str:
    """A draft contract created and activated, returning its id."""
    ok(flags("contract create", **seasonal_args(yard), **extra), db=db)
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])
    ok(["contract", "activate", contract], db=db)
    return contract


def billed_contract(db: Path, yard: dict[str, object], *months: str) -> str:
    """A running contract with one invoice raised for each month given."""
    ok(flags("contract create", **seasonal_args(yard)), db=db)
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])
    ok(["contract", "activate", contract], db=db)
    for month in months:
        ok(["invoice", "run", "--month", month], db=db)
    sent_on_the_first(db)
    return contract


def sent_on_the_first(db: Path) -> None:
    """Date each bill on the first day it covers, as if the run had been made then.

    The command line bills on the real day, and these stories are set in 2026. A bill made in
    its own month, under ``desk_day``, keeps the day it was given.
    """
    with contextlib.closing(sqlite3.connect(db)) as opened, opened:
        opened.execute(
            "UPDATE invoices SET issued_on=period_start "
            "WHERE status='issued' AND issued_on>period_end"
        )


def short_stay_args(yard: dict[str, object]) -> dict[str, object]:
    """The arguments a three-night stay always takes in this module."""
    return {
        "owner": yard["owner"],
        "vessel": yard["vessel"],
        "berth": yard["berth"],
        "plan": "MED-NIGHT",
        "arrival": "2026-06-01",
        "departure": "2026-06-04",
    }
