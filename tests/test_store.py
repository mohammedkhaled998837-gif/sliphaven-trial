"""The yard's shelf: what came in, what went onto a boat, and what a count found.

A shelf that says minus two fenders is a count nobody has done, so issuing refuses to go below what
is there and every change carries the reason it was made.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import seasonal_args


def _item(yard: dict[str, object], *, code: str = "FEN-30") -> str:
    """One line on the shelf: thirty fenders at nine pounds each."""
    ok(
        [
            "store",
            "item",
            "add",
            "--code",
            code,
            "--name",
            "Fender 30cm",
            "--unit",
            "each",
            "--reorder-at",
            "4",
            "--cost",
            "9.00",
        ],
        db=yard["db"],  # type: ignore[arg-type]
    )
    return code


def test_a_new_line_starts_empty_and_shows_on_the_shelf(cli_yard: dict[str, object]) -> None:
    _item(cli_yard)
    payload = invoke_json(["store", "item", "list"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["items"][0]["on_hand"] == 0
    assert payload["items"][0]["below_reorder"] is True


def test_a_delivery_moves_the_shelf_and_the_price(cli_yard: dict[str, object]) -> None:
    _item(cli_yard)
    payload = invoke_json(
        [
            "store",
            "receive",
            "FEN-30",
            "--quantity",
            "12",
            "--cost",
            "9.50",
            "--note",
            "spring order",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["on_hand"] == 12
    assert payload["unit_cost_cents"] == 950
    assert payload["worth_cents"] == 12 * 950


def test_an_issue_that_would_go_below_zero_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "2"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["store", "issue", "FEN-30", "--quantity", "3", "--berth", "A1"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "not that much on the shelf" in error


def test_an_issue_onto_a_boat_leaves_the_rest(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "6"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["store", "issue", "FEN-30", "--quantity", "2", "--berth", "A1", "--note", "mooring lines"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["on_hand"] == 4
    assert payload["movement"]["berth"] is not None
    assert payload["worth_cents"] == 2 * 900


def test_a_count_writes_what_the_shelf_really_holds(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "10"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["store", "count", "FEN-30", "--counted", "7", "--note", "three went missing"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["on_hand"] == 7
    assert payload["difference"] == -3


def test_a_write_off_has_to_say_what_happened(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "5"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["store", "write-off", "FEN-30", "--quantity", "1", "--reason", "   "],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "what happened" in error


def test_the_history_names_every_movement(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "5"], db=db)  # type: ignore[arg-type]
    ok(["store", "issue", "FEN-30", "--quantity", "1", "--berth", "A1"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["store", "history", "FEN-30"], db=db)[1]  # type: ignore[arg-type]
    assert [item["kind"] for item in payload["movements"]] == ["received", "issued"]


def test_the_shopping_list_prices_what_to_buy(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "1"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "store-low"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["items"][0]["to_order"] == 4
    assert payload["cost_cents"] == 4 * 900


def test_the_shelf_value_says_what_is_about_to_be_spent(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "2"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "store-value"], db=db)[1]  # type: ignore[arg-type]
    assert payload["worth_cents"] == 2 * 900
    assert payload["low_count"] == 1
    assert payload["low_worth_cents"] == 2 * 900


def test_the_item_sheet_marks_the_lines_to_buy_again(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "9"], db=db)  # type: ignore[arg-type]
    out = str(tmp_path) + "/shelf.csv"  # type: ignore[operator]
    payload = invoke_json(["export", "store-items", "--out", out], db=db)[1]  # type: ignore[arg-type]
    assert payload["items"] == 1
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0].startswith("code,name,unit")
    assert written[1].endswith(",no," + written[1].rsplit(",", 1)[1])


def test_the_movement_sheet_carries_the_reason(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "4", "--note", "spring order"], db=db)  # type: ignore[arg-type]
    out = str(tmp_path) + "/moves.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "store-movements", "--from", "2026-12-01", "--to", "2027-01-01", "--out", out],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["movements"] == 1
    assert "spring order" in Path(out).read_text(encoding="utf-8")


def test_a_fender_goes_off_the_shelf_and_onto_the_bill(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "5"], db=db)  # type: ignore[arg-type]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    before = invoke_json(["invoice", "show", number], db=db)[1]["total_cents"]  # type: ignore[arg-type]
    payload = invoke_json(
        ["invoice", "charge-store", number, "FEN-30", "--quantity", "2"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["amount_cents"] == 2 * 900
    assert payload["total_cents"] == before + 2 * 900
    assert payload["on_hand"] == 3


def test_charging_stock_that_is_not_there_changes_nothing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    before = invoke_json(["invoice", "show", number], db=db)[1]["total_cents"]  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["invoice", "charge-store", number, "FEN-30", "--quantity", "1"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "not that much on the shelf" in error
    assert invoke_json(["invoice", "show", number], db=db)[1]["total_cents"] == before  # type: ignore[arg-type]


def test_a_re_price_leaves_the_count_alone(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "3"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["store", "item", "price", "FEN-30", "--cost", "11.00"], db=db)[1]  # type: ignore[arg-type]
    assert payload["unit_cost_cents"] == 1100
    assert payload["on_hand"] == 3
    assert payload["was_cents"] == 900
    assert payload["worth_cents"] == 3 * 1100


def test_the_usage_report_names_what_each_boat_took(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "6"], db=db)  # type: ignore[arg-type]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["store", "issue", "FEN-30", "--quantity", "2", "--contract", contract], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "store-usage", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["worth_cents"] == 2 * 900
    assert payload["rows"][0]["owner"] == "A. Fisher"


def test_the_shrinkage_report_counts_what_the_shelf_lost(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "10"], db=db)  # type: ignore[arg-type]
    ok(["store", "write-off", "FEN-30", "--quantity", "1", "--reason", "split"], db=db)  # type: ignore[arg-type]
    ok(["store", "count", "FEN-30", "--counted", "7"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "store-shrinkage", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["written_off"] == 1
    assert payload["counted_short"] == 1
    assert payload["worth_cents"] == 3 * 900


def test_a_retired_line_keeps_its_movements_and_leaves_the_shelf(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "2"], db=db)  # type: ignore[arg-type]
    ok(["store", "issue", "FEN-30", "--quantity", "2", "--berth", "A1"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["store", "item", "retire", "FEN-30", "--reason", "supplier stopped making them"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["retired_on"] is not None
    assert invoke_json(["store", "item", "list"], db=db)[1]["count"] == 0  # type: ignore[arg-type]
    history = invoke_json(["store", "history", "FEN-30"], db=db)[1]  # type: ignore[arg-type]
    assert len(history["movements"]) == 2


def test_a_line_with_stock_still_on_it_is_not_retired(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "1"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["store", "item", "retire", "FEN-30", "--reason", "moving to a bigger size"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "still stock on the shelf" in error


def test_the_usage_sheet_names_the_boats(cli_yard: dict[str, object], tmp_path: object) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "6"], db=db)  # type: ignore[arg-type]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["store", "issue", "FEN-30", "--quantity", "2", "--contract", contract], db=db)  # type: ignore[arg-type]
    out = str(tmp_path) + "/usage.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "store-usage", "--from", "2026-12-01", "--to", "2027-01-01", "--out", out],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["contracts"] == 1
    assert payload["worth_cents"] == 2 * 900
    assert "A. Fisher" in Path(out).read_text(encoding="utf-8")


def test_a_sheet_of_stock_goes_out_in_one_sitting(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "8"], db=db)  # type: ignore[arg-type]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    sheet = Path(str(tmp_path)) / "list.csv"
    sheet.write_text(
        f"code,quantity,contract,note\nFEN-30,2,{contract},mooring\n", encoding="utf-8"
    )
    payload = invoke_json(["store", "issue-sheet", str(sheet)], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["worth_cents"] == 2 * 900
    assert invoke_json(["store", "item", "list"], db=db)[1]["items"][0]["on_hand"] == 6  # type: ignore[arg-type]


def test_a_sheet_that_asks_for_too_much_issues_nothing(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "1"], db=db)  # type: ignore[arg-type]
    sheet = Path(str(tmp_path)) / "list.csv"
    sheet.write_text("code,quantity,berth\nFEN-30,5,A1\n", encoding="utf-8")
    status, _, error = invoke_streams(["store", "issue-sheet", str(sheet)], db=db)  # type: ignore[arg-type]
    assert status == 1
    assert "line 2" in error
    assert invoke_json(["store", "item", "list"], db=db)[1]["items"][0]["on_hand"] == 1  # type: ignore[arg-type]


def test_two_codes_for_one_thing_fold_into_one_line(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "FENDER30", "--name", "Fender 30", "--cost", "9.00"],
        db=db,  # type: ignore[arg-type]
    )
    ok(["store", "receive", "FEN-30", "--quantity", "4"], db=db)  # type: ignore[arg-type]
    ok(["store", "receive", "FENDER30", "--quantity", "3"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        [
            "store",
            "item",
            "merge",
            "FEN-30",
            "FENDER30",
            "--reason",
            "the same fender, keyed twice",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["kept"]["on_hand"] == 7
    assert payload["gone"]["retired_on"] is not None
    assert payload["movements_moved"] == 1
    assert invoke_json(["store", "item", "list"], db=db)[1]["count"] == 1  # type: ignore[arg-type]


def test_the_turn_report_says_what_actually_moved(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "RING-1", "--name", "Life ring", "--cost", "22.00"],
        db=db,  # type: ignore[arg-type]
    )
    ok(["store", "receive", "FEN-30", "--quantity", "6"], db=db)  # type: ignore[arg-type]
    ok(["store", "receive", "RING-1", "--quantity", "2"], db=db)  # type: ignore[arg-type]
    ok(["store", "issue", "FEN-30", "--quantity", "2", "--berth", "A1"], db=db)  # type: ignore[arg-type]
    ok(["store", "issue", "FEN-30", "--quantity", "2", "--berth", "A1"], db=db)  # type: ignore[arg-type]
    ok(["store", "issue", "RING-1", "--quantity", "1", "--berth", "A1"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "store-turn", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["lines"][0]["code"] == "FEN-30"
    assert payload["lines"][0]["issues"] == 2
    assert payload["slowest"] == ["RING-1"]


def _supplier(db: Path, name: str = "Chandlery Ltd") -> str:
    """One supplier on the books, by name."""
    ok(["store", "supplier", "add", "--name", name, "--contact", "rep@example.invalid"], db=db)
    return name


def test_an_order_lists_what_is_coming(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:12:9.25"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["status"] == "ordered"
    assert payload["lines"][0]["quantity"] == 12
    assert payload["worth_cents"] == 12 * 925
    open_orders = invoke_json(["store", "order", "list", "--open-only"], db=db)[1]  # type: ignore[arg-type]
    assert open_orders["count"] == 1


def test_an_order_placed_from_the_reorder_list_covers_every_low_line(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "RING-1", "--name", "Life ring", "--cost", "22.00"],
        db=db,  # type: ignore[arg-type]
    )
    _supplier(db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["store", "order", "from-low", "--supplier", "Chandlery Ltd"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert len(payload["lines"]) == 2
    assert payload["worth_cents"] > 0


def test_a_delivery_lands_at_the_price_the_order_agreed(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    placed = invoke_json(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:12:9.25"],
        db=db,  # type: ignore[arg-type]
    )[1]
    payload = invoke_json(["store", "order", "receive", str(placed["id"])], db=db)[1]  # type: ignore[arg-type]
    assert payload["status"] == "received"
    assert payload["arrived"][0]["on_hand"] == 12
    assert payload["arrived"][0]["unit_cost_cents"] == 925
    shelf = invoke_json(["store", "item", "list"], db=db)[1]["items"][0]  # type: ignore[arg-type]
    assert shelf["unit_cost_cents"] == 925


def test_a_cancelled_order_never_arrives(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    placed = invoke_json(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:4"],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(["store", "order", "cancel", str(placed["id"])], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(["store", "order", "receive", str(placed["id"])], db=db)  # type: ignore[arg-type]
    assert status == 1
    assert "not open" in error
    assert invoke_json(["store", "item", "list"], db=db)[1]["items"][0]["on_hand"] == 0  # type: ignore[arg-type]


def test_one_order_reads_back_with_its_lines(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    placed = invoke_json(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:6:9.10"],
        db=db,  # type: ignore[arg-type]
    )[1]
    payload = invoke_json(["store", "order", "show", str(placed["id"])], db=db)[1]  # type: ignore[arg-type]
    assert payload["status"] == "ordered"
    assert payload["worth_cents"] == 6 * 910


def test_the_order_report_says_what_is_still_coming(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    ok(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:10:9.00"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["report", "store-orders"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["worth_cents"] == 10 * 900
    assert payload["orders"][0]["supplier"] == "Chandlery Ltd"


def test_an_order_that_arrived_leaves_the_report(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    placed = invoke_json(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:10"],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(["store", "order", "receive", str(placed["id"])], db=db)  # type: ignore[arg-type]
    assert invoke_json(["report", "store-orders"], db=db)[1]["count"] == 0  # type: ignore[arg-type]


def test_the_order_sheet_carries_what_is_coming(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    ok(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:8:9.00"],
        db=db,  # type: ignore[arg-type]
    )
    out = str(tmp_path) + "/orders.csv"  # type: ignore[operator]
    payload = invoke_json(["export", "store-orders", "--out", out], db=db)[1]  # type: ignore[arg-type]
    assert payload["orders"] == 1
    assert payload["worth_cents"] == 8 * 900
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0] == "placed,supplier,order,lines,worth,days_open"
    assert "Chandlery Ltd" in written[1]


def test_the_spend_report_counts_only_what_arrived(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    arrived = invoke_json(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:10:9.00"],
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(["store", "order", "receive", str(arrived["id"])], db=db)  # type: ignore[arg-type]
    ok(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:4:9.00"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "store-spend", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["orders"] == 1
    assert payload["worth_cents"] == 10 * 900
    assert payload["suppliers"][0]["supplier"] == "Chandlery Ltd"


def test_one_supplier_shows_what_is_still_coming(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    ok(
        ["store", "order", "add", "--supplier", "Chandlery Ltd", "--item", "FEN-30:5:9.00"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(["store", "supplier", "show", "Chandlery Ltd"], db=db)[1]  # type: ignore[arg-type]
    assert payload["name"] == "Chandlery Ltd"
    assert len(payload["open_orders"]) == 1
    assert payload["open_orders"][0]["worth_cents"] == 5 * 900


def test_a_level_can_be_moved_without_touching_the_count(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "6"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["store", "item", "level", "FEN-30", "--at", "8"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["reorder_at"] == 8
    assert payload["on_hand"] == 6
    assert payload["was_milli"] == 4000
    low = invoke_json(["report", "store-low"], db=db)[1]  # type: ignore[arg-type]
    assert low["count"] == 1


def test_a_negative_level_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    status, _, error = invoke_streams(
        ["store", "item", "level", "FEN-30", "--at", "-2"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "cannot be negative" in error


def test_the_cover_report_measures_what_leaves_the_shelf(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "30", "--on", "2026-10-01"], db=db)  # type: ignore[arg-type]
    ok(
        ["store", "issue", "FEN-30", "--quantity", "20", "--berth", "A1", "--on", "2026-11-01"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "store-cover", "--days", "60", "--within", "20"],
        db=db,  # type: ignore[arg-type]
    )[1]
    line = payload["lines"][0]
    assert line["on_hand"] == 10
    assert line["used"] == 20
    assert line["days_left"] == 30
    assert payload["short"] == 0


def test_a_line_nothing_leaves_is_listed_as_never(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(["store", "receive", "FEN-30", "--quantity", "5"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "store-cover"], db=db)[1]  # type: ignore[arg-type]
    assert payload["still"] == 1
    assert payload["lines"][0]["days_left"] is None


def test_a_line_about_to_run_out_comes_first(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    ok(["store", "receive", "FEN-30", "--quantity", "40", "--on", "2026-10-01"], db=db)  # type: ignore[arg-type]
    ok(["store", "receive", "SHA-08", "--quantity", "40", "--on", "2026-10-01"], db=db)  # type: ignore[arg-type]
    ok(
        ["store", "issue", "SHA-08", "--quantity", "36", "--berth", "A1", "--on", "2026-12-01"],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        ["store", "issue", "FEN-30", "--quantity", "4", "--berth", "A1", "--on", "2026-12-01"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "store-cover", "--days", "90", "--within", "60"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["lines"][0]["code"] == "SHA-08"
    assert payload["short"] == 1


def test_a_substitute_is_what_the_counter_hands_over(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        [
            "store",
            "item",
            "add",
            "--code",
            "FEN-40",
            "--name",
            "Fender 40cm",
            "--cost",
            "12.00",
        ],
        db=db,  # type: ignore[arg-type]
    )
    ok(["store", "receive", "FEN-40", "--quantity", "4"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        [
            "store",
            "item",
            "substitute",
            "add",
            "FEN-30",
            "--with",
            "FEN-40",
            "--note",
            "bigger is fine",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["substitute"] == "FEN-40"
    listed = invoke_json(["store", "item", "substitute", "list", "FEN-30"], db=db)[1]  # type: ignore[arg-type]
    assert listed["count"] == 1
    assert listed["substitutes"][0]["in_stock"] is True
    low = invoke_json(["report", "store-low"], db=db)[1]  # type: ignore[arg-type]
    row = next(item for item in low["items"] if item["code"] == "FEN-30")
    assert row["instead"] == ["FEN-40"]


def test_a_substitute_nobody_has_in_stock_is_not_offered(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "FEN-40", "--name", "Fender 40cm", "--cost", "12.00"],
        db=db,  # type: ignore[arg-type]
    )
    ok(["store", "item", "substitute", "add", "FEN-30", "--with", "FEN-40"], db=db)  # type: ignore[arg-type]
    low = invoke_json(["report", "store-low"], db=db)[1]  # type: ignore[arg-type]
    row = next(item for item in low["items"] if item["code"] == "FEN-30")
    assert row["instead"] == []


def test_a_line_cannot_stand_in_for_itself(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    status, _, error = invoke_streams(
        ["store", "item", "substitute", "add", "FEN-30", "--with", "FEN-30"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "cannot stand in for itself" in error


def test_a_substitute_can_be_taken_off_again(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "FEN-40", "--name", "Fender 40cm", "--cost", "12.00"],
        db=db,  # type: ignore[arg-type]
    )
    ok(["store", "item", "substitute", "add", "FEN-30", "--with", "FEN-40"], db=db)  # type: ignore[arg-type]
    ok(["store", "item", "substitute", "remove", "FEN-30", "--with", "FEN-40"], db=db)  # type: ignore[arg-type]
    listed = invoke_json(["store", "item", "substitute", "list", "FEN-30"], db=db)[1]  # type: ignore[arg-type]
    assert listed["count"] == 0
    status, _, error = invoke_streams(
        ["store", "item", "substitute", "remove", "FEN-30", "--with", "FEN-40"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "does not stand in" in error


def test_a_refusal_says_what_the_counter_can_hand_over(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "FEN-40", "--name", "Fender 40cm", "--cost", "12.00"],
        db=db,  # type: ignore[arg-type]
    )
    ok(["store", "receive", "FEN-30", "--quantity", "1"], db=db)  # type: ignore[arg-type]
    ok(["store", "receive", "FEN-40", "--quantity", "3"], db=db)  # type: ignore[arg-type]
    ok(["store", "item", "substitute", "add", "FEN-30", "--with", "FEN-40"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["store", "issue", "FEN-30", "--quantity", "4", "--berth", "A1"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "not that much on the shelf" in error
    assert "FEN-40" in error


def test_the_substitute_sheet_goes_up_behind_the_counter(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "FEN-40", "--name", "Fender 40cm", "--cost", "12.00"],
        db=db,  # type: ignore[arg-type]
    )
    ok(["store", "receive", "FEN-40", "--quantity", "2"], db=db)  # type: ignore[arg-type]
    ok(
        [
            "store",
            "item",
            "substitute",
            "add",
            "FEN-30",
            "--with",
            "FEN-40",
            "--note",
            "bigger is fine",
        ],
        db=db,  # type: ignore[arg-type]
    )
    out = Path(str(tmp_path)) / "substitutes.csv"
    payload = invoke_json(
        ["export", "store-substitutes", "--out", str(out)],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["in_stock"] == 1
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "item,substitute,name,on_hand,in_stock,note"
    assert written[1] == "FEN-30,FEN-40,Fender 40cm,2,yes,bigger is fine"


def _order(cli_yard: dict[str, object], *, items: tuple[str, ...]) -> str:
    """An order with the lines asked for, from a supplier the yard buys from."""
    db = cli_yard["db"]
    _supplier(db)  # type: ignore[arg-type]
    placed = invoke_json(
        flags("store order add", supplier="Chandlery Ltd", item=items),
        db=db,  # type: ignore[arg-type]
    )[1]
    return str(placed["id"])


def test_a_short_delivery_leaves_the_order_open(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    order = _order(cli_yard, items=("FEN-30:10", "SHA-08:4"))
    payload = invoke_json(
        ["store", "order", "receive", order, "--line", "FEN-30:10"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["status"] == "ordered"
    assert payload["received_on"] is None
    lines = {line["code"]: line for line in payload["lines"]}
    assert len(lines) == 2
    assert payload["outstanding"] == 4


def test_the_last_line_in_closes_the_order(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    order = _order(cli_yard, items=("FEN-30:10", "SHA-08:4"))
    invoke_json(
        ["store", "order", "receive", order, "--line", "FEN-30:10"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["store", "order", "receive", order, "--line", "SHA-08:4"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["status"] == "received"
    assert payload["received_on"] is not None
    assert payload["outstanding"] == 0


def test_a_line_can_come_in_two_deliveries(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    order = _order(cli_yard, items=("FEN-30:10",))
    first = invoke_json(
        ["store", "order", "receive", order, "--line", "FEN-30:4"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert first["lines"][0]["received"] == 4
    assert first["lines"][0]["outstanding"] == 6
    second = invoke_json(
        ["store", "order", "receive", order, "--line", "FEN-30:6"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert second["status"] == "received"
    shelf = invoke_json(["store", "item", "list"], db=db)[1]  # type: ignore[arg-type]
    assert shelf["items"][0]["on_hand"] == 10


def test_a_delivery_bigger_than_the_order_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    order = _order(cli_yard, items=("FEN-30:4",))
    status, _, error = invoke_streams(
        ["store", "order", "receive", order, "--line", "FEN-30:9"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "more than the order" in error


def test_a_line_that_is_not_on_the_order_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    order = _order(cli_yard, items=("FEN-30:4",))
    status, _, error = invoke_streams(
        ["store", "order", "receive", order, "--line", "SHA-08:1"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "not on the order" in error


def test_the_order_report_says_what_is_still_coming_after_a_short_delivery(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    order = _order(cli_yard, items=("FEN-30:10", "SHA-08:4"))
    invoke_json(["store", "order", "receive", order, "--line", "FEN-30:10"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "store-orders"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    row = payload["orders"][0]
    assert row["outstanding"] == 4
    assert row["part_delivered"] is True


def test_another_line_goes_on_an_open_order(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    order = _order(cli_yard, items=("FEN-30:4",))
    payload = invoke_json(
        ["store", "order", "line", order, "--item", "SHA-08", "--quantity", "2"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert len(payload["lines"]) == 2
    assert payload["outstanding"] == 6
    assert payload["lines"][1]["code"] == "SHA-08"


def test_a_line_already_on_the_order_is_not_added_twice(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    order = _order(cli_yard, items=("FEN-30:4",))
    status, _, error = invoke_streams(
        ["store", "order", "line", order, "--item", "FEN-30", "--quantity", "2"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already on the order" in error


def test_a_line_the_supplier_cannot_fill_comes_off(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    order = _order(cli_yard, items=("FEN-30:4", "SHA-08:2"))
    shown = invoke_json(["store", "order", "show", order], db=db)[1]  # type: ignore[arg-type]
    line_id = str(shown["lines"][1]["id"])
    payload = invoke_json(["store", "order", "drop-line", order, line_id], db=db)[1]  # type: ignore[arg-type]
    assert len(payload["lines"]) == 1


def test_a_line_that_has_arrived_cannot_come_off(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _item(cli_yard, code="SHA-08")
    order = _order(cli_yard, items=("FEN-30:4", "SHA-08:2"))
    invoke_json(["store", "order", "receive", order, "--line", "FEN-30:4"], db=db)  # type: ignore[arg-type]
    shown = invoke_json(["store", "order", "show", order], db=db)[1]  # type: ignore[arg-type]
    line_id = str(shown["lines"][0]["id"])
    status, _, error = invoke_streams(
        ["store", "order", "drop-line", order, line_id],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "already arrived" in error


def test_the_supplier_report_counts_what_each_one_did(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _supplier(db)  # type: ignore[arg-type]
    placed = invoke_json(
        flags("store order add", supplier="Chandlery Ltd", item=("FEN-30:4",), on="2026-12-20"),
        db=db,  # type: ignore[arg-type]
    )[1]
    ok(
        ["store", "order", "receive", str(placed["id"]), "--on", "2026-12-29"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "supplier-reliability", "--from", "2026-12-01", "--to", "2027-02-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["suppliers"] == 1
    row = payload["by_supplier"][0]
    assert row["name"] == "Chandlery Ltd"
    assert row["placed"] == 1
    assert row["arrived"] == 1
    assert row["reliable"] is True
    assert row["average_days"] == 9


def test_an_order_still_out_is_counted_as_open(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _order(cli_yard, items=("FEN-30:4",))
    payload = invoke_json(
        ["report", "supplier-reliability", "--from", "2026-12-01", "--to", "2027-02-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    row = payload["by_supplier"][0]
    assert row["open_now"] == 1
    assert row["arrived"] == 0
    assert row["reliable"] is False


def test_a_window_with_no_orders_says_so(cli_yard: dict[str, object]) -> None:
    status, out, _ = invoke_streams(
        ["report", "supplier-reliability", "--from", "2026-11-01", "--to", "2026-11-30"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 0
    assert "nothing was ordered" in out


def test_the_supplier_sheet_carries_the_count(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    _order(cli_yard, items=("FEN-30:4",))
    out = Path(str(tmp_path)) / "suppliers.csv"
    payload = invoke_json(
        [
            "export",
            "supplier-reliability",
            "--from",
            "2026-12-01",
            "--to",
            "2027-02-01",
            "--out",
            str(out),
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["suppliers"] == 1
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "supplier,placed,arrived,average_days,open,part_in,cancelled,id"
    assert written[1].startswith("Chandlery Ltd,1,0,0,1,0,0,")


def test_the_price_trend_shows_a_line_climbing(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "receive", "FEN-30", "--quantity", "4", "--cost", "9.00", "--on", "2026-10-05"],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        ["store", "receive", "FEN-30", "--quantity", "4", "--cost", "11.00", "--on", "2026-12-05"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        ["report", "store-prices", "--from", "2026-10-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["climbed"] == 1
    assert payload["worst_bps"] == 2222
    line = payload["lines"][0]
    assert line["first_cents"] == 900
    assert line["last_cents"] == 1100
    assert [month["month"] for month in line["months"]] == ["2026-10", "2026-12"]


def test_a_line_that_never_came_in_is_not_on_the_trend(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    status, out, _ = invoke_streams(
        ["report", "store-prices", "--from", "2026-10-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 0
    assert "nothing came onto the shelf" in out


def test_the_price_sheet_carries_every_month(cli_yard: dict[str, object], tmp_path: object) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "receive", "FEN-30", "--quantity", "4", "--cost", "9.00", "--on", "2026-10-05"],
        db=db,  # type: ignore[arg-type]
    )
    ok(
        ["store", "receive", "FEN-30", "--quantity", "4", "--cost", "11.00", "--on", "2026-12-05"],
        db=db,  # type: ignore[arg-type]
    )
    out = Path(str(tmp_path)) / "prices.csv"
    payload = invoke_json(
        ["export", "store-prices", "--from", "2026-10-01", "--to", "2027-01-01", "--out", str(out)],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["lines"] == 1
    assert payload["rows"] == 2
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "code,name,month,quantity,unit_cost"
    assert written[1] == "FEN-30,Fender 30cm,2026-10,4,9.00"


def test_a_retired_line_can_name_what_replaces_it(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _item(cli_yard)
    ok(
        ["store", "item", "add", "--code", "FEN-40", "--name", "Fender 40cm", "--cost", "12.00"],
        db=db,  # type: ignore[arg-type]
    )
    payload = invoke_json(
        [
            "store",
            "item",
            "retire",
            "FEN-30",
            "--reason",
            "supplier stopped making them",
            "--with",
            "FEN-40",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["retired_on"] is not None
    assert payload["replaced_by"] == "FEN-40"
    listed = invoke_json(["store", "item", "substitute", "list", "FEN-30"], db=db)[1]  # type: ignore[arg-type]
    assert listed["count"] == 1
    assert listed["substitutes"][0]["code"] == "FEN-40"
