"""Dial readings, changes of boat and closed months through the desk commands."""

import json
from datetime import date

import pytest

from tests.cli_runner import flags, invoke_streams
from tests.cli_yard import seasonal_args, short_stay_args
from tests.test_money_days import pay, revenue, run


def summer(yard, **terms):
    run(
        yard,
        "plan add",
        code="DIAL",
        class_="medium",
        season="summer",
        unit="month",
        amount="900",
        effective_from="2026-01-01",
        tier=["50:20", "150:35", "open:60"],
        water_per_m3="2.50",
    )
    return sign(yard, **terms)


def sign(yard, **terms):
    args = dict(seasonal_args(yard), plan="DIAL")
    args.update(terms)
    ref = run(yard, "contract create", **args)["id"]
    run(yard, "contract activate", ref)
    return ref


def read(yard, ref, day, kwh, **options):
    return run(yard, "meter record", contract=ref, berth="A1", on=day, kwh=kwh, **options)


def issue(yard, month, amount):
    reply = run(yard, "invoice run", month=month)
    assert reply["new_cents"] == amount
    return reply["invoiced"][0]["number"]


def power(yard, month, kwh):
    report = run(yard, "report power", month=month)
    assert report["metered_kwh_milli"] == report["billed_kwh_milli"] == kwh * 1000
    return report


@pytest.mark.parametrize("settlement", ["none", "part", "full"])
def test_boundary_correction_prices_both_invoices(cli_yard, desk_day, settlement):
    y = cli_yard
    desk_day(date(2026, 5, 31))
    ref = summer(y)
    assert "zero" in read(y, ref, "2026-05-07", 50)["note"]
    mid = read(y, ref, "2026-05-14", 100)["id"]
    last = read(y, ref, "2026-05-31", 200)["id"]
    may = issue(y, "2026-05", 97500)
    first = power(y, "2026-05", 200)
    desk_day(date(2026, 6, 30))
    read(y, ref, "2026-06-30", 290)
    june = issue(y, "2026-06", 92400)
    second = power(y, "2026-06", 90)
    if settlement != "none":
        pay(y, may, "975" if settlement == "full" else "500", "2026-06-30")
        receipt = pay(y, june, "924" if settlement == "full" else "500", "2026-06-30")
    desk_day(date(2026, 7, 8))
    change = run(y, "meter correct", last, kwh=210, rebill=True, reason="verified dial")
    assert change["adjustments"] == {may: 600, june: -350}
    assert revenue(y, "2026-07") == 250
    assert power(y, "2026-05", 200) == first
    assert power(y, "2026-06", 90) == second
    if settlement == "full":
        assert run(y, "payment receipt", payment=receipt)["available_cents"] == 350
        assert run(y, "invoice show", may)["outstanding_cents"] == 600
    check_account_and_repeat(y, mid, last, may, june)


def check_account_and_repeat(y, mid, last, may, june):
    lines = run(y, "report account", y["owner"], from_="2026-07-01", to="2026-07-31")["entries"]
    assert len(lines) == 2
    assert all("meter corrected" not in line["description"] for line in lines)
    assert (
        run(y, "meter correct", mid, kwh=105, rebill=True, reason="checked again")["rebilled_cents"]
        == 0
    )
    assert run(y, "meter correct", last, kwh=200, rebill=True, reason="final dial")[
        "adjustments"
    ] == {may: -600, june: 350}
    assert revenue(y, "2026-07") == 0


def test_change_of_dial(cli_yard):
    y = cli_yard
    ref = summer(y)
    read(y, ref, "2026-05-10", 400)
    run(
        y,
        "meter swap",
        "A1",
        on="2026-05-15",
        old_serial="M1",
        new_serial="M2",
        closing=412,
        opening=0,
    )
    read(y, ref, "2026-05-31", 30)
    issue(y, "2026-05", 112020)
    power(y, "2026-05", 442)
    rows = run(y, "meter list", contract=ref)
    assert rows["consumed_milli"] == 442000
    assert [x["used_since_previous_milli"] for x in rows["readings"]] == [None, 12000, 30000]


def test_missing_month_and_late_insert(cli_yard):
    y = cli_yard
    ref = summer(y)
    read(y, ref, "2026-05-31", 50)
    issue(y, "2026-05", 91000)
    read(y, ref, "2026-07-31", 140)
    number = issue(y, "2026-07", 92400)
    status, _, error = invoke_streams(
        flags("meter record", contract=ref, berth="A1", on="2026-06-30", kwh=80), db=y
    )
    assert status and number in error
    issue(y, "2026-06", 90000)
    power(y, "2026-06", 0)
    power(y, "2026-07", 90)


def test_empty_berth_and_new_boat(cli_yard):
    y = cli_yard
    ref = summer(y, end="2026-06-01")
    read(y, ref, "2026-05-31", 200)
    run(y, "meter record", berth="A1", on="2026-06-07", vacant=True, kwh=207)
    run(
        y,
        "meter swap",
        "A1",
        on="2026-06-15",
        old_serial="M1",
        new_serial="M2",
        closing=212,
        opening=20,
    )
    assert run(y, "report power", month="2026-06")["vacant_kwh_milli"] == 12000
    assert run(y, "report leakage", month="2026-06")["vacant_kwh_milli"] == 12000
    following = sign(y, start="2026-07-01")
    read(y, following, "2026-07-31", 80, opening=30)
    issue(y, "2026-07", 91000)
    assert power(y, "2026-07", 50)["vacant_kwh_milli"] == 10000


def test_next_contract_inherits_the_last_dial(cli_yard):
    y = cli_yard
    first = summer(y, end="2026-06-01")
    second = sign(y, start="2026-06-01")
    read(y, first, "2026-05-31", 200)
    read(y, second, "2026-06-30", 290)
    issue(y, "2026-06", 92400)
    power(y, "2026-06", 90)


def test_visiting_boat_has_its_own_opening(cli_yard):
    y = cli_yard
    run(y, "stay create", **short_stay_args(y))
    ref = run(y, "stay list")["stays"][0]["id"]
    run(y, "stay checkin", ref)
    for kind, key in [("meter", "kwh"), ("water", "litres")]:
        run(y, kind + " record", stay=ref, berth="A1", on="2026-06-01", opening=500, **{key: 550})
        run(y, kind + " record", stay=ref, berth="A1", on="2026-06-03", **{key: 580})
    run(y, "stay checkout", ref, on="2026-06-04")
    assert run(y, "report power", month="2026-06")["metered_kwh_milli"] == 80000
    assert run(y, "report water", month="2026-06")["metered_litres"] == 80


def test_water_and_imported_power(cli_yard, tmp_path, desk_day):
    y = cli_yard
    desk_day(date(2026, 6, 30))
    ref = summer(y)
    for command, field in [("meters", "kwh"), ("water", "litres")]:
        sheet = tmp_path / (command + ".csv")
        sheet.write_text(
            f"berth,date,{field}\nA1,2026-05-07,50\nA1,2026-05-31,200\nA1,2026-06-30,290\n"
        )
        assert run(y, "import " + command, file=sheet)["created_count"] == 3
    may = issue(y, "2026-05", 97550)
    june = issue(y, "2026-06", 92423)
    for month, units in [("2026-05", 200), ("2026-06", 90)]:
        water = run(y, "report water", month=month)
        assert water["metered_litres"] == water["billed_litres"] == units
        power(y, month, units)
    dial = run(y, "water list", contract=ref)["readings"][1]["id"]
    desk_day(date(2026, 7, 8))
    result = run(y, "water correct", dial, litres=210, reason="verified dial", rebill=True)
    assert result["adjustments"] == {may: 3, june: -3}


def test_termination_is_invisible_before_notice(cli_yard, desk_day):
    y = cli_yard
    desk_day(date(2026, 5, 31))
    ref = summer(y)

    def sheets():
        return [
            run(y, "report " + command, on="2026-05-31", days=days)
            for command, days in [("season-close", 60), ("season-close", 200), ("departures", 60)]
        ]

    before = sheets()
    assert len(before[1]["contracts"]) == 1
    desk_day(date(2026, 7, 8))
    run(y, "contract terminate", ref)
    assert sheets() == before


def test_water_swap_has_a_nonzero_start(cli_yard):
    y = cli_yard
    ref = summer(y)
    run(y, "water record", berth="A1", contract=ref, on="2026-05-10", litres=400)
    run(
        y,
        "water swap",
        "A1",
        on="2026-05-15",
        old_serial="W1",
        new_serial="W2",
        closing=412,
        opening=10,
    )
    run(y, "water record", berth="A1", contract=ref, on="2026-05-31", litres=40)
    assert run(y, "water swaps", "A1")["swaps"][0]["opening"] == 10
    issue(y, "2026-05", 90111)
    report = run(y, "report water", month="2026-05")
    assert report["metered_litres"] == report["billed_litres"] == 442


def test_later_extension_preserves_original_end(cli_yard, desk_day):
    y = cli_yard
    desk_day(date(2026, 5, 31))
    ref = summer(y, end="2026-08-01")
    before = run(y, "report season-close", on="2026-05-31")
    assert len(before["contracts"]) == 1
    desk_day(date(2026, 7, 8))
    run(y, "contract extend", ref, end="2026-11-01")
    assert run(y, "report season-close", on="2026-05-31") == before


def test_spikes_use_intervals_and_trend_uses_the_total(cli_yard):
    y = cli_yard
    ref = summer(y)
    for day, dial in [(1, 80), (8, 82), (15, 85), (22, 400)]:
        read(y, ref, f"2026-05-{day:02}", dial)
    spike = run(y, "report power-spikes", on="2026-05-31")["spikes"][0]
    assert (spike["kwh"], spike["usual_kwh"], spike["ratio"]) == (315, 3, 105)
    trend = run(y, "report power-trend", month="2026-05", months=1)
    assert trend["months"][0]["metered_kwh_milli"] == 400000
    assert run(y, "report power-allowance", month="2026-05")["over_kwh_milli"] == 400000
    assert run(y, "report unread", month="2026-05")["count"] == 0
    assert run(y, "report meter-gap", on="2026-05-31")["count"] == 0


def test_old_sum_is_retained_until_explicit_review(raw_connection, clock, tmp_path, desk_day):
    """Version 49 charged 50+100+200 at 20 cents. A corrected 210 costs 42.00."""
    from sliphaven.money import Money
    from sliphaven.periods import month_bounds
    from sliphaven.spec.charges import ChargeLine
    from sliphaven.spec.enums import ChargeKind
    from sliphaven.store.migrations import apply_migrations, load_migrations
    from sliphaven.store.repositories.invoices import InvoiceRepository
    from sliphaven.store.repositories.rate_plans import RatePlanRepository
    from tests import factories

    db = raw_connection
    apply_migrations(db, clock=clock, migrations=load_migrations()[:49])
    y = factories.make_monthly_yard(db, clock)
    RatePlanRepository(db, clock).add_tier(
        y["plan"].id, ordinal=1, up_to_kwh_milli=None, cents_per_kwh=20
    )
    ref = factories.make_yard_contract(db, clock, y)
    for day, kwh in [(7, 50), (14, 100), (31, 200)]:
        db.execute(
            "INSERT INTO meter_readings(id,berth_id,contract_id,read_on,kwh_milli,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (
                f"old{day}",
                y["berth"].id,
                ref.id,
                date(2026, 5, day).isoformat(),
                kwh * 1000,
                clock.now().isoformat(),
            ),
        )
    bill = InvoiceRepository(db, clock).create(
        subject_kind="contract",
        subject_id=ref.id,
        period=month_bounds(2026, 5),
        issue=True,
        actor="ops",
        lines=[ChargeLine(ChargeKind.POWER, "Power", 350000, Money(20))],
    )
    db.commit()
    assert apply_migrations(db, clock=clock) == [50, 51, 52]
    desk_day(date(2026, 7, 8))
    file = tmp_path / "empty.db"
    before = power(file, "2026-05", 350)
    args = flags("meter correct", "old31", kwh=210, rebill=True, reason="dial confirmed")
    status, _, error = invoke_streams(args, db=file)
    assert status == 1
    assert "--accept-legacy" in error and "old sum" in error
    assert run(file, "invoice show", bill.number)["total_cents"] == 7000
    result = run(
        file,
        "meter correct",
        "old31",
        kwh=210,
        rebill=True,
        reason="dial confirmed",
        accept_legacy=True,
    )
    assert result["adjustments"] == {bill.number: -2800}
    assert power(file, "2026-05", 350) == before
    power(file, "2026-07", -140)
    assert (
        run(file, "meter correct", "old31", kwh=215, rebill=True, reason="verified dial")[
            "rebilled_cents"
        ]
        == 100
    )


def test_new_boat_and_previous_boat_use_their_own_prices(cli_yard, desk_day):
    from tests.test_money_days import agreement

    y = cli_yard
    desk_day(date(2026, 6, 30))
    first = summer(y, end="2026-06-01")
    second = agreement(y, "NEXT", "900", "2026-06-01", "2026-07-01", tier="open:20")
    last = read(y, first, "2026-05-31", 200)["id"]
    read(y, second, "2026-06-30", 290)
    may = issue(y, "2026-05", 97500)
    june = issue(y, "2026-06", 91800)
    desk_day(date(2026, 7, 8))
    change = run(y, "meter correct", last, kwh=210, rebill=True, reason="handover dial")
    assert change["adjustments"] == {may: 600, june: -200}
    history = run(y, "meter history", last)["events"]
    assert json.loads(history[-1]["detail"])["adjustments"] == change["adjustments"]


def test_late_import_reports_the_billed_successor(cli_yard, tmp_path):
    y = cli_yard
    ref = summer(y)
    read(y, ref, "2026-06-30", 90)
    june = issue(y, "2026-06", 92400)
    sheet = tmp_path / "late.csv"
    sheet.write_text("berth,date,kwh\nA1,2026-05-31,50\n")
    status, out, error = invoke_streams(flags("import meters", file=sheet), db=y)
    assert status and june in out + error
    power(y, "2026-06", 90)


def test_three_meters_across_four_months(cli_yard):
    y = cli_yard
    ref = summer(y)
    read(y, ref, "2026-05-31", 350, opening=300)
    for month, old, new, closing, opening, dial in [
        ("06", "M1", "M2", 360, 20, 60),
        ("07", "M2", "M3", 80, 10, 40),
    ]:
        run(
            y,
            "meter swap",
            "A1",
            on=f"2026-{month}-12",
            old_serial=old,
            new_serial=new,
            closing=closing,
            opening=opening,
        )
        read(y, ref, f"2026-{month}-28", dial)
    read(y, ref, "2026-08-31", 90)
    for month in ["05", "06", "07", "08"]:
        issue(y, "2026-" + month, 91000)
        power(y, "2026-" + month, 50)
    assert run(y, "meter list", contract=ref)["consumed_milli"] == 200000


def test_single_statement_line_for_a_73_charge(cli_yard, desk_day):
    from tests.test_money_days import agreement

    y = cli_yard
    desk_day(date(2026, 5, 31))
    ref = agreement(y, "SINGLE", "900", "2026-05-01", "2026-06-01", tier="open:100")
    dial = read(y, ref, "2026-05-31", 100)["id"]
    issue(y, "2026-05", 100000)
    desk_day(date(2026, 7, 8))
    run(y, "meter correct", dial, kwh=173, reason="checked dial", rebill=True)
    report = run(y, "report account", y["owner"], from_="2026-07-01", to="2026-07-31")
    assert len(report["entries"]) == 1
    line = report["entries"][0]
    assert line["charge_cents"] == 7300
    assert line["description"] == "corrected meter reading of 2026-05-31: checked dial"
    assert run(y, "report manual-charges", month="2026-07")["count"] == 0


def test_later_month_not_yet_issued_uses_corrected_baseline(cli_yard, desk_day):
    y = cli_yard
    desk_day(date(2026, 5, 31))
    ref = summer(y)
    dial = read(y, ref, "2026-05-31", 200)["id"]
    may = issue(y, "2026-05", 97500)
    desk_day(date(2026, 7, 8))
    read(y, ref, "2026-06-30", 290)
    assert run(y, "meter correct", dial, kwh=210, reason="confirmed dial", rebill=True)[
        "adjustments"
    ] == {may: 600}
    issue(y, "2026-06", 92050)
    power(y, "2026-06", 80)
    power(y, "2026-05", 200)
    power(y, "2026-07", 10)


def test_vacant_water_and_opening_are_separate(cli_yard):
    y = cli_yard
    first = summer(y, end="2026-06-01")
    run(y, "water record", berth="A1", contract=first, on="2026-05-31", litres=400)
    run(y, "water record", berth="A1", vacant=True, on="2026-06-30", litres=480)
    assert run(y, "report water", month="2026-06")["vacant_litres"] == 80
    ref = sign(y, start="2026-07-01")
    run(y, "water record", berth="A1", contract=ref, on="2026-07-31", opening=500, litres=700)
    issue(y, "2026-07", 90050)
    water = run(y, "report water", month="2026-07")
    assert water["vacant_litres"] == 20
    assert water["metered_litres"] == water["billed_litres"] == 200


def test_spike_threshold_compares_differences(cli_yard):
    y = cli_yard
    ref = summer(y)
    for day, dial in [(1, 100), (8, 200), (15, 300), (22, 500)]:
        read(y, ref, f"2026-06-{day:02}", dial)
    assert run(y, "report power-spikes", on="2026-06-30")["count"] == 0
    assert run(y, "report power-spikes", on="2026-06-30", ratio="1.5")["count"] == 1


def test_swap_closing_is_fixed_and_replacement_starts_at_opening(cli_yard):
    y = cli_yard
    ref = summer(y)
    change = run(
        y,
        "meter swap",
        "A1",
        on="2026-05-12",
        old_serial="F1",
        new_serial="F2",
        closing=50,
        opening=10,
    )
    assert "zero" in change["note"]
    status, _, err = invoke_streams(
        flags("meter correct", change["reading"], kwh=60, reason="check closing"), db=y
    )
    assert status and "swap readings are fixed" in err
    assert read(y, ref, "2026-05-31", 30)["used"] == 20
    issue(y, "2026-05", 91700)
    power(y, "2026-05", 70)
