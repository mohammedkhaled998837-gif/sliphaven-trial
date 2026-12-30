"""A berth lent to a guest for nights inside the holder's season.

The window has to sit inside the contract and cannot overlap another sublet, and the yard's share is
written on the record so it is not worked out from memory at the end of the season.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import seasonal_args


def _contract(yard: dict[str, object]) -> str:
    """A summer contract on the medium berth, running May to November."""
    db = yard["db"]
    ok(flags("contract create", **seasonal_args(yard)), db=db)  # type: ignore[arg-type]
    return str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]


def _let(
    yard: dict[str, object], contract: str, *, start: str, end: str, guest: str = "D. Silva"
) -> dict:
    """Lend the berth for a few nights and return the payload."""
    return invoke_json(
        [
            "contract",
            "sublet",
            "add",
            contract,
            "--guest",
            guest,
            "--from",
            start,
            "--to",
            end,
            "--nightly",
            "40.00",
            "--share",
            "2500",
        ],
        db=yard["db"],  # type: ignore[arg-type]
    )[1]


def test_a_berth_lent_for_a_fortnight_carries_the_share(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    payload = _let(cli_yard, contract, start="2026-07-01", end="2026-07-15")
    assert payload["nights"] == 14
    assert payload["worth_cents"] == 14 * 4000
    assert payload["share_cents"] == 14 * 4000 * 2500 // 10000


def test_nights_outside_the_season_are_refused(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    status, _, error = invoke_streams(
        [
            "contract",
            "sublet",
            "add",
            contract,
            "--guest",
            "D. Silva",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-05",
            "--nightly",
            "40.00",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "inside the season" in error


def test_two_guests_cannot_have_the_same_nights(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    status, _, error = invoke_streams(
        [
            "contract",
            "sublet",
            "add",
            contract,
            "--guest",
            "K. Abara",
            "--from",
            "2026-07-06",
            "--to",
            "2026-07-10",
            "--nightly",
            "40.00",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already lent" in error


def test_a_cancelled_sublet_leaves_the_nights_free(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    first = _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    ok(["contract", "sublet", "cancel", str(first["id"]), "--on", "2026-06-20"], db=cli_yard["db"])  # type: ignore[arg-type]
    again = _let(cli_yard, contract, start="2026-07-02", end="2026-07-06", guest="K. Abara")
    assert again["guest"] == "K. Abara"
    listed = invoke_json(["contract", "sublet", "list", contract], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert [item["cancelled_on"] is not None for item in listed["sublets"]] == [True, False]


def test_the_report_puts_the_share_in_one_figure(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    payload = invoke_json(
        ["report", "sublets", "--from", "2026-07-01", "--to", "2026-08-01"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["nights"] == 7
    assert payload["worth_cents"] == 7 * 4000
    assert payload["share_cents"] == 7 * 4000 * 2500 // 10000
    assert payload["sublets"][0]["berth"] == "A1"


def test_a_cancelled_sublet_stays_on_the_report(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    first = _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    ok(["contract", "sublet", "cancel", str(first["id"]), "--on", "2026-06-20"], db=cli_yard["db"])  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "sublets", "--from", "2026-07-01", "--to", "2026-08-01"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["cancelled"] == 1
    assert payload["nights"] == 0
    assert payload["share_cents"] == 0


def test_the_sheet_carries_the_share_and_the_cancellation(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    contract = _contract(cli_yard)
    _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    out = str(tmp_path) + "/sublets.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "sublets", "--from", "2026-07-01", "--to", "2026-08-01", "--out", out],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["sublets"] == 1
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0].startswith("from,to,berth,holder,guest")
    assert "D. Silva" in written[1]


def _issued_invoice(yard: dict[str, object], contract: str) -> str:
    """Bill the season for one month and hand back the number on the invoice."""
    ok(["contract", "activate", contract], db=yard["db"])  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=yard["db"])  # type: ignore[arg-type]
    return str(invoke_json(["invoice", "list"], db=yard["db"])[1]["invoices"][0]["number"])  # type: ignore[arg-type]


def test_the_yard_bills_its_share_of_the_sublet(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    lent = _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    number = _issued_invoice(cli_yard, contract)
    before = invoke_json(["invoice", "show", number], db=cli_yard["db"])[1]["total_cents"]  # type: ignore[arg-type]
    payload = invoke_json(
        ["invoice", "charge-sublet", number, str(lent["id"])],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["share_cents"] == 7 * 4000 * 2500 // 10000
    assert payload["total_cents"] == before + payload["share_cents"]


def test_a_cancelled_sublet_earns_nothing_to_charge(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    lent = _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    number = _issued_invoice(cli_yard, contract)
    ok(["contract", "sublet", "cancel", str(lent["id"]), "--on", "2026-06-20"], db=cli_yard["db"])  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["invoice", "charge-sublet", number, str(lent["id"])],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "cancelled sublet" in error


def test_the_holder_report_names_who_lends(cli_yard: dict[str, object]) -> None:
    contract = _contract(cli_yard)
    _let(cli_yard, contract, start="2026-07-01", end="2026-07-08")
    _let(cli_yard, contract, start="2026-08-01", end="2026-08-05", guest="K. Abara")
    payload = invoke_json(
        ["report", "sublet-holders", "--from", "2026-07-01", "--to", "2026-09-01"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["holders"][0]["holder"] == "A. Fisher"
    assert payload["holders"][0]["lets"] == 2
    assert payload["holders"][0]["nights"] == 11
    assert payload["share_cents"] == 11 * 4000 * 2500 // 10000
