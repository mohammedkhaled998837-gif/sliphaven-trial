"""The fuel dock: what comes into a tank, what goes out of it, and what the litre made.

A tank cannot sell what it has not got, and the margin on a litre is the sale price less what it
cost when the tank was filled, so both figures are on the record and the movement carries the price
it happened at.
"""

from __future__ import annotations

from pathlib import Path

from tests.cli_runner import flags, invoke_json, invoke_streams, ok


def _tank(yard: dict[str, object], *, code: str = "D1") -> str:
    """A diesel tank of ten thousand litres, bought at 85p and sold at £1.35."""
    ok(
        [
            "fuel",
            "tank",
            "add",
            "--code",
            code,
            "--grade",
            "diesel",
            "--capacity",
            "10000",
            "--cost",
            "0.85",
            "--price",
            "1.35",
        ],
        db=yard["db"],  # type: ignore[arg-type]
    )
    return code


def test_a_new_tank_starts_empty(cli_yard: dict[str, object]) -> None:
    _tank(cli_yard)
    payload = invoke_json(["fuel", "tank", "list"], db=cli_yard["db"])[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["tanks"][0]["litres"] == 0
    assert payload["tanks"][0]["capacity"] == 10000


def test_a_delivery_fills_the_tank_and_sets_the_cost(cli_yard: dict[str, object]) -> None:
    _tank(cli_yard)
    payload = invoke_json(
        ["fuel", "deliver", "D1", "--litres", "5000", "--cost", "0.90"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )[1]
    assert payload["litres"] == 5000
    assert payload["cost_cents_per_litre"] == 90
    assert payload["worth_cents"] == 5000 * 90


def test_a_delivery_bigger_than_the_tank_is_refused(cli_yard: dict[str, object]) -> None:
    _tank(cli_yard)
    status, _, error = invoke_streams(
        ["fuel", "deliver", "D1", "--litres", "12000"],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert status == 1
    assert "not got room" in error


def test_a_sale_carries_its_margin(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "2000"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["fuel", "sell", "D1", "--litres", "50"], db=db)[1]  # type: ignore[arg-type]
    assert payload["taken_cents"] == 50 * 135
    assert payload["margin_cents"] == 50 * (135 - 85)
    assert payload["litres"] == 1950


def test_a_sale_of_fuel_that_is_not_there_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "20"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["fuel", "sell", "D1", "--litres", "50"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "not got that much" in error
    assert invoke_json(["fuel", "tank", "list"], db=db)[1]["tanks"][0]["litres"] == 20  # type: ignore[arg-type]


def test_the_pump_price_can_move_without_touching_the_tank(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "100"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["fuel", "price", "D1", "--price", "1.45"], db=db)[1]  # type: ignore[arg-type]
    assert payload["price_cents_per_litre"] == 145
    assert payload["litres"] == 100
    assert payload["margin_cents"] == 100 * (145 - 85)


def test_a_dip_writes_what_the_stick_says(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["fuel", "dip", "D1", "--litres", "480"], db=db)[1]  # type: ignore[arg-type]
    assert payload["litres"] == 480
    assert payload["difference"] == -20


def test_a_loss_has_to_say_what_happened(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500"], db=db)  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["fuel", "loss", "D1", "--litres", "5", "--reason", "  "],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 2
    assert "what happened" in error
    assert invoke_json(["fuel", "tank", "list"], db=db)[1]["tanks"][0]["litres"] == 500  # type: ignore[arg-type]


def test_the_history_names_every_movement(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "40"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "loss", "D1", "--litres", "2", "--reason", "hose split"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["fuel", "history", "D1"], db=db)[1]  # type: ignore[arg-type]
    assert [item["kind"] for item in payload["movements"]] == ["delivery", "sale", "loss"]


def test_the_stock_report_prices_the_tanks_and_marks_the_low_one(
    cli_yard: dict[str, object],
) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "2000"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(["report", "fuel-stock"], db=db)[1]  # type: ignore[arg-type]
    assert payload["count"] == 1
    assert payload["litres"] == 2000
    assert payload["worth_cents"] == 2000 * 85
    assert payload["margin_cents"] == 2000 * (135 - 85)
    assert payload["low"] == ["D1"]


def test_the_sales_report_adds_up_the_pump(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "1000"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "60"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "40", "--berth", "A1"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-sales", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    assert payload["litres"] == 100
    assert payload["taken_cents"] == 100 * 135
    assert payload["margin_cents"] == 100 * (135 - 85)
    assert payload["to_boats"] == 1


def test_the_movement_sheet_carries_the_price_on_each_line(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500", "--note", "road tanker"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "20"], db=db)  # type: ignore[arg-type]
    out = str(tmp_path) + "/fuel.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "fuel-movements", "--from", "2026-12-01", "--to", "2027-01-01", "--out", out],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["movements"] == 2
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0].startswith("on,tank,kind,litres,price")
    assert "road tanker" in written[1]


def test_the_sales_sheet_puts_the_margin_beside_the_money(
    cli_yard: dict[str, object], tmp_path: object
) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "100"], db=db)  # type: ignore[arg-type]
    out = str(tmp_path) + "/sales.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "fuel-sales", "--from", "2026-12-01", "--to", "2027-01-01", "--out", out],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["sales"] == 1
    assert payload["taken_cents"] == 100 * 135
    assert payload["margin_cents"] == 100 * (135 - 85)


def test_fuel_on_a_boat_s_account_goes_on_the_bill(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import seasonal_args

    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500"], db=db)  # type: ignore[arg-type]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    before = invoke_json(["invoice", "show", number], db=db)[1]["total_cents"]  # type: ignore[arg-type]
    payload = invoke_json(
        ["invoice", "charge-fuel", number, "D1", "--litres", "80"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["taken_cents"] == 80 * 135
    assert payload["total_cents"] == before + 80 * 135
    assert payload["left_litres"] == 420


def test_fuel_that_is_not_in_the_tank_stays_off_the_bill(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import seasonal_args

    db = cli_yard["db"]
    _tank(cli_yard)
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["contract", "activate", contract], db=db)  # type: ignore[arg-type]
    ok(["invoice", "run", "--month", "2026-06"], db=db)  # type: ignore[arg-type]
    number = str(invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"])  # type: ignore[arg-type]
    before = invoke_json(["invoice", "show", number], db=db)[1]["total_cents"]  # type: ignore[arg-type]
    status, _, error = invoke_streams(
        ["invoice", "charge-fuel", number, "D1", "--litres", "5"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 1
    assert "not got that much" in error
    assert invoke_json(["invoice", "show", number], db=db)[1]["total_cents"] == before  # type: ignore[arg-type]


def test_the_loss_report_adds_up_what_the_dock_lost(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "1000"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "loss", "D1", "--litres", "10", "--reason", "hose split"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "dip", "D1", "--litres", "960"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-losses", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["written_off"] == 1
    assert payload["dipped_short"] == 1
    assert payload["litres"] == 40
    assert payload["worth_cents"] == 40 * 85


def test_the_margin_report_prices_a_litre(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "1000"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "200"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-margin", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["litres"] == 200
    assert payload["taken_cents"] == 200 * 135
    assert payload["margin_cents"] == 200 * (135 - 85)
    assert payload["tanks"][0]["per_litre_cents"] == 50


def test_the_customer_report_says_what_went_on_accounts(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import seasonal_args

    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "1000"], db=db)  # type: ignore[arg-type]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "100", "--contract", contract], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "50"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-customers", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["litres"] == 100
    assert payload["pump_litres"] == 150
    assert payload["boats"][0]["owner"] == "A. Fisher"
    assert payload["taken_cents"] == 100 * 135


def test_the_customer_sheet_names_the_boats(cli_yard: dict[str, object], tmp_path: object) -> None:
    from tests.cli_yard import seasonal_args

    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500"], db=db)  # type: ignore[arg-type]
    ok(flags("contract create", **seasonal_args(cli_yard)), db=db)  # type: ignore[arg-type]
    contract = str(invoke_json(["contract", "list"], db=db)[1]["contracts"][0]["id"])  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "70", "--contract", contract], db=db)  # type: ignore[arg-type]
    out = str(tmp_path) + "/accounts.csv"  # type: ignore[operator]
    payload = invoke_json(
        ["export", "fuel-customers", "--from", "2026-12-01", "--to", "2027-01-01", "--out", out],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["boats"] == 1
    assert payload["litres"] == 70
    written = Path(out).read_text(encoding="utf-8").splitlines()
    assert written[0] == "owner,contract,sales,litres,taken,margin"
    assert "A. Fisher" in written[1]


def test_the_trend_puts_a_month_on_each_line(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "1000"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "100", "--on", "2026-11-10"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "sell", "D1", "--litres", "50", "--on", "2026-12-10"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-trend", "--from", "2026-11-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 2
    assert [row["month"] for row in payload["months"]] == ["2026-11", "2026-12"]
    assert payload["months"][0]["litres"] == 100
    assert payload["litres"] == 150
    assert payload["margin_cents"] == 150 * (135 - 85)


def test_the_price_history_names_when_the_pump_moved(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "price", "D1", "--cost", "0.95", "--price", "1.45"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-prices", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["count"] == 1
    assert payload["changes"][0]["tank"] == "D1"
    assert payload["changes"][0]["margin_cents"] == 145 - 95


def test_the_dip_report_says_which_way_the_gauge_is_wrong(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500", "--on", "2026-12-01"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "dip", "D1", "--litres", "480", "--on", "2026-12-05"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "dip", "D1", "--litres", "470", "--on", "2026-12-12"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-dips", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["dips"] == 2
    tank = payload["by_tank"][0]
    assert tank["tank"] == "D1"
    assert tank["down_litres"] == 30
    assert tank["up_litres"] == 0
    assert tank["net_litres"] == -30


def test_a_dip_up_shows_as_fuel_the_gauge_lost(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500", "--on", "2026-12-01"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "dip", "D1", "--litres", "520", "--on", "2026-12-05"], db=db)  # type: ignore[arg-type]
    payload = invoke_json(
        ["report", "fuel-dips", "--from", "2026-12-01", "--to", "2027-01-01"],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["net_litres"] == 20
    assert payload["by_tank"][0]["up_litres"] == 20


def test_a_window_with_no_dips_says_so(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    status, out, _ = invoke_streams(
        ["report", "fuel-dips", "--from", "2026-11-01", "--to", "2026-11-30"],
        db=db,  # type: ignore[arg-type]
    )
    assert status == 0
    assert "nobody dipped" in out


def test_the_dip_sheet_carries_every_tank(cli_yard: dict[str, object], tmp_path: object) -> None:
    db = cli_yard["db"]
    _tank(cli_yard)
    ok(["fuel", "deliver", "D1", "--litres", "500", "--on", "2026-12-01"], db=db)  # type: ignore[arg-type]
    ok(["fuel", "dip", "D1", "--litres", "460", "--on", "2026-12-06"], db=db)  # type: ignore[arg-type]
    out = Path(str(tmp_path)) / "dips.csv"
    payload = invoke_json(
        ["export", "fuel-dips", "--from", "2026-12-01", "--to", "2027-01-01", "--out", str(out)],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["dips"] == 1
    assert payload["net_litres"] == -40
    written = out.read_text(encoding="utf-8").splitlines()
    assert written[0] == "tank,dips,up_litres,down_litres,net_litres"
    assert written[1] == "D1,1,0,40,-40"
