"""The contracts ending this season, and the blockers on each.

Closing a contract is not a date passing: the balance has to be cleared, the deposit given back, and
the boat insured for the days it is still on the berth.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args, sent_on_the_first


def _ending(cli_yard: dict[str, object], deposit: str = "500.00") -> str:
    """A contract ending inside the season, holding a deposit and billed for one month."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard), deposit=deposit), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-10"], db=db)  # type: ignore[arg-type]
    if deposit != "0":
        ok(
            ["contract", "deposit", "take", contract, "--amount", deposit, "--on", "2026-05-02"],
            db=db,  # type: ignore[arg-type]
        )
    return contract


def test_a_contract_closing_with_money_open_names_the_blockers(cli_yard: dict[str, object]) -> None:
    _ending(cli_yard)
    payload = invoke_json(
        ["report", "season-close", "--on", "2026-06-01", "--days", "200"], db=cli_yard["db"]
    )[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    row = payload["contracts"][0]
    assert row["ready"] is False
    assert "balance outstanding" not in row["blockers"]
    assert payload["owed_cents"] == 0
    assert "deposit still held" in row["blockers"]
    assert "no insurance on file" in row["blockers"]


def test_cover_that_lapses_before_the_end_is_a_blocker(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _ending(cli_yard)
    ok(
        [
            "vessel",
            "document",
            "record",
            str(cli_yard["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2026-09-30",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "season-close", "--on", "2026-06-01", "--days", "200"], db=db)[
        1
    ]  # type: ignore[arg-type]
    assert "insurance lapses before the contract ends" in payload["contracts"][0]["blockers"]


def test_a_settled_contract_with_no_deposit_is_ready(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _ending(cli_yard, deposit="0")
    sent_on_the_first(db)  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    owed = invoke_json(["report", "season-close", "--on", "2026-10-19", "--days", "200"], db=db)[1][
        "owed_cents"
    ]  # type: ignore[arg-type]
    assert owed == 124000
    ok(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            f"{owed / 100:.2f}",
            "--method",
            "transfer",
            "--on",
            "2026-10-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        [
            "vessel",
            "document",
            "record",
            str(cli_yard["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2027-06-30",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "season-close", "--on", "2026-06-01", "--days", "200"], db=db)[
        1
    ]  # type: ignore[arg-type]
    assert payload["ready"] == 1
    assert payload["by_blocker"] == {}
