"""The accounts to look at before the season is renewed.

Arrears say how much is owed and nothing else; the age of the debt and whether the owner is
answering is what turns a balance into a decision.
"""

from __future__ import annotations

from tests.cli_runner import flags, invoke_json, ok
from tests.cli_yard import seasonal_args, sent_on_the_first


def _behind(cli_yard: dict[str, object], month: str = "2026-06") -> str:
    """A contract billed for a month and left unpaid."""
    db = cli_yard["db"]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", month], db=db)  # type: ignore[arg-type]
    return contract


def test_an_owner_with_an_unpaid_bill_is_on_the_list(cli_yard: dict[str, object]) -> None:
    _behind(cli_yard)
    payload = invoke_json(["report", "watchlist"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    account = payload["accounts"][0]
    assert account["owner_name"] == "A. Fisher"
    assert account["owed_cents"] > 0
    assert account["band"] in {"0-30", "31-60", "61-90", "90+"}


def test_an_owner_who_paid_is_not_on_the_list(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _behind(cli_yard)
    sent_on_the_first(db)  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    owed = invoke_json(["report", "watchlist"], db=db)[1]["accounts"][0]["owed_cents"]  # type: ignore[arg-type]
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
            "2026-06-20",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "watchlist"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 0


def test_a_disputed_bill_means_the_owner_is_answering(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _behind(cli_yard)
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    ok(
        [
            "invoice",
            "dispute",
            number,
            "--reason",
            "power read belongs to the next berth",
            "--on",
            "2026-06-25",
        ],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "watchlist", "--on", "2027-04-30"], db=db)[1]  # type: ignore[arg-type]
    account = payload["accounts"][0]
    assert account["disputing"] == 1
    assert account["silent"] is False


def test_an_old_undisputed_debt_reads_as_silent(cli_yard: dict[str, object]) -> None:
    _behind(cli_yard)
    payload = invoke_json(["report", "watchlist", "--on", "2027-04-30"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["silent"] == 1
    assert payload["accounts"][0]["band"] == "90+"
