"""A boat that changed hands, and the history that stays where it is.

The vessel record moves to the new owner; the contracts it ran and the invoices it was billed stay
with the owner who signed for them. A boat with an agreement still running is refused, because the
next bill would go to somebody who never signed for the berth.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.cli_yard import add_vessel, billed_contract


def _second_owner(cli_yard: dict[str, object]) -> str:
    ok(["owner", "add", "--name", "B. Harbour"], db=cli_yard["db"])  # type: ignore[arg-type]
    owners = invoke_json(["owner", "list"], db=cli_yard["db"])[1]["owners"]
    return str(owners[-1]["id"])


def test_a_sold_boat_moves_to_its_new_owner(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    buyer = _second_owner(cli_yard)
    payload = invoke_json(
        ["vessel", "transfer", str(cli_yard["vessel"]), "--to", buyer, "--reason", "sold"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["to_owner"] == buyer
    assert payload["from_owner"] == str(cli_yard["owner"])
    vessel = invoke_json(["vessel", "list"], db=db)[1]["vessels"][0]
    assert vessel["owner_id"] == buyer


def test_a_boat_with_a_running_contract_cannot_change_hands(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    buyer = _second_owner(cli_yard)
    status, _out, errors = invoke_streams(
        ["vessel", "transfer", str(cli_yard["vessel"]), "--to", buyer],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "still has an agreement running" in errors


def test_a_boat_cannot_be_moved_to_the_owner_it_already_has(cli_yard: dict[str, object]) -> None:
    status, _out, errors = invoke_streams(
        ["vessel", "transfer", str(cli_yard["vessel"]), "--to", str(cli_yard["owner"])],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "already belongs" in errors


def test_the_history_stays_with_the_owner_who_signed(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    contract = billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    ok(["contract", "terminate", contract], db=db)  # type: ignore[arg-type]
    buyer = _second_owner(cli_yard)
    ok(["vessel", "transfer", str(cli_yard["vessel"]), "--to", buyer], db=db)  # type: ignore[arg-type]
    invoices = invoke_json(["invoice", "list"], db=db)[1]["invoices"]
    assert invoices
    assert invoices[0]["subject_id"] == contract


def test_a_boat_bought_by_an_owner_that_does_not_exist_is_refused(
    cli_yard: dict[str, object],
) -> None:
    status, _out, errors = invoke_streams(
        ["vessel", "transfer", str(cli_yard["vessel"]), "--to", "own_nope"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 2
    assert "no owner" in errors


def test_a_second_boat_can_be_added_and_moved(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    boat = add_vessel(db, str(cli_yard["owner"]), registration="US-55")  # type: ignore[arg-type]
    buyer = _second_owner(cli_yard)
    payload = invoke_json(["vessel", "transfer", boat, "--to", buyer], db=db)[1]  # type: ignore[arg-type]
    assert payload["vessel"] == boat
    assert payload["name"]
