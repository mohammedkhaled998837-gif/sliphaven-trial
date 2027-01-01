"""The office closes May and fixes its paperwork in July through the real commands."""

from datetime import date

import pytest

from tests.cli_runner import flags, invoke_json, invoke_streams, ok
from tests.cli_yard import live_contract, seasonal_args, sent_on_the_first


def run(yard, command, *args, **options):
    argv = flags(command, *args, **options)
    status, result = invoke_json(argv, db=yard)
    assert status == 0, (argv, result)
    return result


def bill(yard):
    agreement = live_contract(yard["db"], yard)
    reading = run(
        yard, "meter record", berth=yard["berth"], contract=agreement, on="2026-05-25", kwh=150
    )["id"]
    result = run(yard, "invoice run", month="2026-05")
    assert result["new_cents"] == 128000
    return reading, result["invoiced"][0]["number"]


def correct(yard, reading, kwh):
    return run(yard, "meter correct", reading, kwh=kwh, reason="dial verified", rebill=True)[
        "rebilled_cents"
    ]


def pay(yard, number, amount, on):
    return run(yard, "payment record", invoice=number, amount=amount, method="cash", on=on)["id"]


@pytest.mark.parametrize(("units", "delta"), [(120, -900), (180, 900)])
def test_block_price_in_both_directions(cli_yard, units, delta):
    reading, number = bill(cli_yard)
    assert correct(cli_yard, reading, units) == delta
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 128000 + delta


def test_paid_rebill_only_frees_or_requests_the_difference(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    reading, number = bill(cli_yard)
    payment = pay(cli_yard, number, "1280.00", "2026-05-31")
    desk_day(date(2026, 7, 5))
    assert correct(cli_yard, reading, 120) == -900
    assert run(cli_yard, "payment receipt", payment=payment)["available_cents"] == 900
    assert correct(cli_yard, reading, 180) == 1800
    assert run(cli_yard, "payment receipt", payment=payment)["available_cents"] == 0
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 900
    changes = run(cli_yard, "report meter-corrections", month="2026-07")
    assert [(row["was"], row["now"]) for row in changes["readings"]] == [
        (150000, 120000),
        (120000, 180000),
    ]
    history = run(cli_yard, "meter history", reading)["events"]
    assert [row["actor"] for row in history[1:]] == ["ops", "ops"]


def test_terminated_since_the_month_still_needs_a_bill(cli_yard, desk_day):
    desk_day(date(2026, 7, 5))
    agreement = live_contract(cli_yard["db"], cli_yard)
    run(cli_yard, "contract terminate", agreement)
    assert run(cli_yard, "report unbilled", month="2026-05")["count"] == 1
    assert run(cli_yard, "invoice run", month="2026-05")["new_cents"] == 124000
    assert run(cli_yard, "report unbilled", month="2026-05")["count"] == 0


MONTHLY = [
    "revenue",
    "revenue-docks",
    "occupancy-trend",
    "accounts",
    "aged",
    "aged-docks",
    "berth-mix",
    "summary",
    "cash",
    "write-offs",
    "collections",
    "meter-corrections",
    "water-corrections",
    "credit-notes",
    "deposit-flow",
    "forfeits",
    "leakage",
    "manual-charges",
    "power",
    "late-fees",
    "unbilled",
    "refunds",
    "reversals",
    "dock-takings",
    "takings",
    "fee-waivers",
    "water",
    "berths",
    "compare",
    "contractors",
    "cost-per-berth",
    "deposit-owners",
    "dispute-owners",
    "disputes",
    "fee-trend",
    "gaps",
    "maintenance",
    "moorage-mix",
    "payment-speed",
    "power-allowance",
    "power-trend",
    "reversal-owners",
    "unread",
    "water-trend",
    "work-margin",
    "work-variance",
]


def snapshot(yard):
    commands = [flags("report " + name, month="2026-05") for name in MONTHLY]
    commands.extend(
        flags("report " + name, as_of="2026-05-31") for name in ("arrears", "overdue", "position")
    )
    commands.extend(
        flags("report " + name, on="2026-05-31")
        for name in (
            "desk-day",
            "day",
            "arrivals",
            "departures",
            "season-turn",
            "deposits-due",
            "plans",
            "plan-late",
            "plan-cash",
            "reminders",
            "fee-accrual",
            "deposit-cover",
            "deposit-return",
            "season-close",
            "power-spikes",
            "watchlist",
            "unbilled-work",
            "meter-gap",
            "vacancy",
        )
    )
    commands.extend(
        flags("report " + name, from_="2026-05-01", to="2026-05-31")
        for name in (
            "fuel-sales",
            "fuel-dips",
            "fuel-trend",
            "occupancy",
            "supplier-reliability",
            "fuel-margin",
            "fuel-customers",
            "fuel-prices",
            "fuel-losses",
            "store-spend",
            "store-usage",
            "store-shrinkage",
            "store-turn",
            "store-prices",
            "sublets",
            "sublet-holders",
        )
    )
    commands.extend(
        [
            flags("invoice list", month="2026-05"),
            flags("payment book", from_="2026-05-01", to="2026-05-31"),
            flags(
                "report contract-account",
                run(yard, "contract list")["contracts"][0]["id"],
                from_="2026-05-01",
                to="2026-05-31",
            ),
            flags("report aging", as_of="2026-05-31"),
            flags("report account", yard["owner"], from_="2026-05-01", to="2026-05-31"),
        ]
    )
    results = {argv[1]: ok([*argv, "--json"], db=yard) for argv in commands}
    assert len(results) == len(commands)
    return results


def csv_files(yard, directory):
    window = {"from_": "2026-05-01", "to": "2026-05-31"}
    sheets = {
        "ledger": flags("export ledger", since="2026-05-01", until="2026-05-31"),
        "invoices": flags("export invoices", month="2026-05"),
        "payments": flags("export payments", **window),
        "account": flags("export account", yard["owner"], **window),
        "statement": flags(
            "export statement", owner=yard["owner"], from_="2026-05-01", to="2026-06-01"
        ),
        "collections": flags("export collections", month="2026-05"),
        "aged": flags("export aged", month="2026-05"),
    }
    result = {}
    directory.mkdir()
    for name, argv in sheets.items():
        destination = directory / (name + ".csv")
        ok([*argv, "--out", str(destination)], db=yard)
        result[name] = destination.read_bytes()
    return result


def test_may_is_identical_after_july_changes(cli_yard, desk_day, tmp_path):
    desk_day(date(2026, 5, 31))
    reading, number = bill(cli_yard)
    first = pay(cli_yard, number, "100", "2026-05-31")
    pay(cli_yard, number, "300", "2026-05-31")
    before = snapshot(cli_yard)
    import json

    contract = json.loads(before["contract-account"])
    assert (contract["charged_cents"], contract["closing_cents"]) == (128000, 88000)
    exports = csv_files(cli_yard, tmp_path / "before")
    desk_day(date(2026, 7, 1))
    run(cli_yard, "payment reverse", first, reason="bank returned")
    desk_day(date(2026, 7, 2))
    run(cli_yard, "payment refund", invoice=number, amount="15", reason="partial return")
    desk_day(date(2026, 7, 3))
    run(cli_yard, "plan revise", "MED-MONTH", from_="2026-07-01", amount="1300", as_="REVISED")
    assert correct(cli_yard, reading, 180) == 900
    desk_day(date(2026, 7, 4))
    run(
        cli_yard,
        "invoice credit",
        invoice=number,
        amount="41",
        reason="agreed credit",
        on="2026-07-04",
    )
    desk_day(date(2026, 7, 5))
    run(cli_yard, "invoice write-off", number, amount="20", reason="agreed loss")
    for day, (key, cents) in enumerate(
        [
            ("reversed", 10000),
            ("refunded", 1500),
            ("billed", 900),
            ("credited", 4100),
            ("written_off", 2000),
        ],
        start=1,
    ):
        sheet = run(cli_yard, "report desk-day", on=f"2026-07-0{day}")
        assert not sheet["quiet"]
        assert sheet[key + "_cents"] == cents
    assert snapshot(cli_yard) == before
    assert csv_files(cli_yard, tmp_path / "after") == exports
    assert run(cli_yard, "report revenue", months=1, month="2026-05")["total_cents"] == 128000
    assert run(cli_yard, "report revenue", months=1, month="2026-07")["total_cents"] == -3200
    july = run(cli_yard, "report account", cli_yard["owner"], from_="2026-07-01", to="2026-07-31")
    assert july["opening_cents"] == 88000
    assert july["closing_cents"] == 94300
    assert {entry["on"] for entry in july["entries"]} == {f"2026-07-0{i}" for i in range(1, 6)}


def test_void_and_reissue_do_not_rewrite_service_month(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    _, number = bill(cli_yard)
    before = snapshot(cli_yard)
    desk_day(date(2026, 7, 1))
    run(cli_yard, "invoice void", number, reason="wrong form")
    assert run(cli_yard, "report revenue", months=1, month="2026-07")["total_cents"] == -128000
    assert snapshot(cli_yard) == before
    run(cli_yard, "invoice reissue", number, reason="correct form", draft=True)
    assert snapshot(cli_yard) == before
    assert run(cli_yard, "report revenue", months=1, month="2026-07")["total_cents"] == -128000


def test_metered_water_rounds_the_period_once(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    run(
        cli_yard,
        "plan add",
        code="METERED",
        class_="medium",
        season="summer",
        unit="month",
        amount="1240",
        effective_from="2026-01-01",
        water_per_m3="2.50",
    )
    args = seasonal_args(cli_yard)
    args["plan"] = "METERED"
    run(cli_yard, "contract create", **args)
    agreement = run(cli_yard, "contract list")["contracts"][0]["id"]
    run(cli_yard, "contract activate", agreement)
    reading = run(
        cli_yard,
        "water record",
        berth=cli_yard["berth"],
        contract=agreement,
        litres=2,
        on="2026-05-25",
    )["id"]
    assert run(cli_yard, "invoice run", month="2026-05")["new_cents"] == 124001
    desk_day(date(2026, 7, 1))
    for litres, delta in [(4, 0), (6, 1), (1, -2)]:
        result = run(
            cli_yard, "water correct", reading, litres=litres, reason="dial verified", rebill=True
        )
        assert result["rebilled_cents"] == delta
    assert run(cli_yard, "report water", month="2026-05")["metered_litres"] == 2
    assert run(cli_yard, "report revenue", months=1, month="2026-07")["total_cents"] == -1


def test_no_future_money_and_no_second_refund(cli_yard):
    _, number = bill(cli_yard)
    status, _, error = invoke_streams(
        flags("payment record", invoice=number, amount="15", method="cash", on="2099-01-01"),
        db=cli_yard,
    )
    assert status == 2
    assert "after today" in error
    sent_on_the_first(cli_yard["db"])
    pay(cli_yard, number, "15", "2026-06-01")
    refund = flags("payment refund", invoice=number, amount="15", reason="duplicate transfer")
    ok(refund, db=cli_yard)
    assert invoke_streams(refund, db=cli_yard)[0] == 1
    assert run(cli_yard, "report takings", month="2026-05")["total_cents"] == 0
    assert run(cli_yard, "report takings", month="2026-06")["total_cents"] == 1500


def agreement(yard, code, amount, start, end, *, size="medium", tier=None):
    run(
        yard,
        "plan add",
        code=code,
        class_=size,
        season="winter",
        unit="month",
        amount=amount,
        effective_from="2026-01-01",
        tier=tier,
    )
    args = dict(seasonal_args(yard), start=start, end=end, plan=code)
    ref = run(yard, "contract create", **args)["id"]
    run(yard, "contract activate", ref)
    return ref


def revenue(yard, month, months=1):
    return run(yard, "report revenue", month=month, months=months)["total_cents"]


def test_receipt_predating_a_correction_can_be_entered_later(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    reading, number = bill(cli_yard)
    desk_day(date(2026, 7, 2))
    assert correct(cli_yard, reading, 120) == -900
    payment = pay(cli_yard, number, "1280", "2026-06-01")
    assert run(cli_yard, "payment receipt", payment=payment)["available_cents"] == 900
    assert run(cli_yard, "report takings", month="2026-06")["total_cents"] == 128000
    assert run(cli_yard, "db verify")["clean"]


def test_age_and_interest_on_the_increment(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    reading, number = bill(cli_yard)
    desk_day(date(2026, 7, 1))
    assert correct(cli_yard, reading, 180) == 900
    desk_day(date(2026, 7, 11))
    assert run(cli_yard, "report aging", as_of="2026-07-11")["buckets"] == {
        "0-30": 900,
        "31-60": 128000,
        "61-90": 0,
        "90+": 0,
    }
    for on in ["2026-07-10", "2026-07-11"]:
        assert run(cli_yard, "db verify")["clean"]
        assert run(cli_yard, "report overdue", as_of=on, grace_days=0)["total_cents"] == 128900
    fee = run(cli_yard, "invoice late-fee", number, on="2026-07-11", rate_bps=3650, grace_days=0)
    assert fee["amount_cents"] == 5257


def test_year_end_reissue_and_credit(cli_yard, desk_day):
    desk_day(date(2026, 12, 31))
    agreement(cli_yard, "YEAR", "160", "2026-12-01", "2027-02-01")
    number = run(cli_yard, "invoice run", month="2026-12")["invoiced"][0]["number"]
    desk_day(date(2027, 1, 11))
    run(cli_yard, "invoice void", number, reason="wrong form")
    assert revenue(cli_yard, "2027-01") == -16000
    new = run(cli_yard, "invoice reissue", number, reason="right form")["number"]
    desk_day(date(2027, 2, 11))
    run(
        cli_yard,
        "invoice credit",
        invoice=new,
        amount="41",
        reason="agreed credit",
        on="2027-02-11",
    )
    assert [revenue(cli_yard, "2026-12", months) for months in (1, 3, 12)] == [16000] * 3
    assert revenue(cli_yard, "2027-01") == 0
    assert revenue(cli_yard, "2027-02") == -4100
    statement = run(
        cli_yard, "report account", cli_yard["owner"], from_="2027-02-01", to="2027-02-28"
    )
    assert (statement["opening_cents"], statement["closing_cents"]) == (16000, 11900)


def test_march_two_owners_and_april_movements(cli_yard, desk_day):
    from tests.cli_yard import add_vessel

    desk_day(date(2026, 3, 31))
    agreement(cli_yard, "FIRST", "1000", "2026-03-01", "2026-04-01")
    owner = run(cli_yard, "owner add", name="South Dock")["id"]
    vessel = add_vessel(cli_yard["db"], owner, name="Wind", registration="ZZ-2222")
    other = dict(cli_yard, owner=owner, vessel=vessel, berth=cli_yard["large"])
    agreement(other, "SECOND", "500", "2026-03-01", "2026-04-01", size="large")
    result = run(cli_yard, "invoice run", month="2026-03")
    assert result["new_cents"] == 150000
    first, second = sorted(
        [i["number"] for i in result["invoiced"]],
        key=lambda n: -run(cli_yard, "invoice show", n)["total_cents"],
    )
    desk_day(date(2026, 4, 1))
    run(
        cli_yard,
        "invoice credit",
        invoice=first,
        amount="200",
        reason="agreed credit",
        on="2026-04-01",
    )
    run(cli_yard, "invoice void", second, reason="cancelled contract")
    assert (revenue(cli_yard, "2026-03"), revenue(cli_yard, "2026-04")) == (150000, -70000)
    for yard, start, end in [(cli_yard, 100000, 80000), (other, 50000, 0)]:
        report = run(yard, "report account", yard["owner"], from_="2026-04-01", to="2026-04-30")
        assert (report["opening_cents"], report["closing_cents"]) == (start, end)


def test_original_price_survives_a_new_plan(cli_yard, desk_day):
    desk_day(date(2026, 3, 31))
    agreement_id = agreement(cli_yard, "BASE", "100", "2026-03-01", "2026-04-01", tier="open:10000")
    reading = run(
        cli_yard,
        "meter record",
        berth=cli_yard["berth"],
        contract=agreement_id,
        on="2026-03-25",
        kwh=10,
    )["id"]
    assert run(cli_yard, "invoice run", month="2026-03")["new_cents"] == 110000
    desk_day(date(2026, 4, 1))
    run(
        cli_yard,
        "plan add",
        code="NEXT",
        class_="medium",
        season="winter",
        unit="month",
        amount="130",
        effective_from="2026-04-01",
        tier="open:13000",
    )
    assert correct(cli_yard, reading, 9) == -10000
    assert revenue(cli_yard, "2026-04") == -10000


def test_cancelled_draft_and_backup(cli_yard, tmp_path, desk_day):
    desk_day(date(2026, 5, 31))
    _, number = bill(cli_yard)
    run(cli_yard, "invoice void", number, reason="wrong form")
    before = snapshot(cli_yard)
    draft = run(cli_yard, "invoice reissue", number, reason="new form", draft=True)
    assert snapshot(cli_yard) == before
    run(cli_yard, "invoice void", draft["number"], reason="wrong form")
    assert snapshot(cli_yard) == before
    number = run(cli_yard, "invoice reissue", number, reason="final copy")["number"]
    pay(cli_yard, number, "300", "2026-05-31")
    before = snapshot(cli_yard)
    copy = tmp_path / "copy.db"
    run(cli_yard, "db backup", copy)
    restored = dict(cli_yard, db=tmp_path / "restored.db")
    run(restored, "db restore", copy, yes=True)
    assert snapshot(restored) == before
    assert run(restored, "invoice show", number)["outstanding_cents"] == 98000


@pytest.mark.parametrize(
    ("kind", "description", "on"),
    [
        ("power", "different lettering", "2026-11-20"),
        ("water", "different item", "2026-11-20"),
        ("power", "different date", "2026-11-19"),
    ],
)
def test_replacement_charge_stays_on_replacement_day(cli_yard, desk_day, kind, description, on):
    desk_day(date(2026, 11, 20))
    agreement(cli_yard, "AUTUMN", "160", "2026-11-01", "2026-12-01")
    number = run(cli_yard, "invoice run", month="2026-11")["invoiced"][0]["number"]
    desk_day(date(2026, 12, 11))
    run(cli_yard, "invoice void", number, reason="wrong form")
    new = run(cli_yard, "invoice reissue", number, reason="right form")["number"]
    args = {"invoice": new, "kind": kind, "description": description, "amount": "10"}
    status, _, error = invoke_streams(flags("invoice charge", on=on, **args), db=cli_yard)
    assert status == 1
    assert f"invoice charge --invoice {new} --kind {kind}" in error
    run(cli_yard, "invoice charge", on="2026-12-11", **args)
    run(cli_yard, "invoice charge", on="2026-12-11", **dict(args, description="extra purchase"))
    assert (revenue(cli_yard, "2026-11"), revenue(cli_yard, "2026-12")) == (16000, 2000)


def test_the_same_excess_cannot_be_returned_twice(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    reading, number = bill(cli_yard)
    receipt = pay(cli_yard, number, "1280", "2026-05-31")
    desk_day(date(2026, 7, 1))
    assert correct(cli_yard, reading, 100) == -1500
    refund = flags(
        "payment refund", invoice=number, payment=receipt, amount="15", reason="meter credit"
    )
    assert run(cli_yard, "payment receipt", payment=receipt)["available_cents"] == 1500
    ok(refund, db=cli_yard)
    assert invoke_streams(refund, db=cli_yard)[0] == 1
    assert run(cli_yard, "payment receipt", payment=receipt)["available_cents"] == 0
    assert correct(cli_yard, reading, 150) == 1500
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 1500
    assert run(cli_yard, "db verify")["clean"]


def test_original_owner_keeps_the_paid_statement(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    _, number = bill(cli_yard)
    ref = run(cli_yard, "invoice show", number)["subject_id"]
    payment = pay(cli_yard, number, "1280", "2026-05-31")
    buyer = run(cli_yard, "owner add", name="South Dock")["id"]
    window = {"from_": "2026-05-01", "to": "2026-05-31"}
    before = run(cli_yard, "report account", cli_yard["owner"], **window)
    receipt = run(cli_yard, "payment receipt", payment=payment)
    desk_day(date(2026, 7, 1))
    run(cli_yard, "contract transfer", ref, owner=buyer)
    assert run(cli_yard, "report account", cli_yard["owner"], **window) == before
    assert run(cli_yard, "payment receipt", payment=payment) == receipt
    assert run(cli_yard, "report account", buyer, **window)["entries"] == []


def test_the_month_checks_identify_the_missing_reading_and_bill(cli_yard, desk_day):
    from tests.cli_yard import add_vessel

    desk_day(date(2026, 3, 1))
    first = agreement(cli_yard, "FIRST", "1000", "2026-03-01", "2026-04-01")
    vessel = add_vessel(cli_yard["db"], cli_yard["owner"], name="Wind", registration="ZZ-2222")
    other = dict(cli_yard, vessel=vessel, berth=cli_yard["large"])
    second = agreement(other, "SECOND", "500", "2026-03-01", "2026-04-01", size="large")
    run(cli_yard, "meter record", berth=cli_yard["berth"], contract=first, on="2026-03-01", kwh=0)
    assert run(cli_yard, "report unread", month="2026-03")["count"] == 1
    assert run(cli_yard, "report meter-gap", on="2026-03-01")["count"] == 1
    assert run(cli_yard, "report unbilled", month="2026-03")["count"] == 2
    run(cli_yard, "meter record", berth=other["berth"], contract=second, on="2026-03-01", kwh=0)
    rows = run(cli_yard, "invoice run", month="2026-03")["invoiced"]
    big, small = sorted(
        [r["number"] for r in rows], key=lambda n: -run(cli_yard, "invoice show", n)["total_cents"]
    )
    desk_day(date(2026, 3, 20))
    assert (
        run(cli_yard, "invoice late-fee", big, rate_bps=3650, grace_days=0)["amount_cents"] == 1900
    )
    run(cli_yard, "invoice waive-fee", invoice=big, amount="19", reason="fee waived")
    pay(cli_yard, big, "1000", "2026-03-20")
    pay(cli_yard, small, "200", "2026-03-20")
    check_month(cli_yard)


def check_month(yard):
    for name in ("unread", "unbilled"):
        assert run(yard, "report " + name, month="2026-03")["count"] == 0
    for name in ("meter-gap", "unbilled-work", "power-spikes"):
        assert run(yard, "report " + name, on="2026-03-20")["count"] == 0
    assert run(yard, "report gaps", month="2026-03")["gap_days"] == 0
    assert run(yard, "report berths", month="2026-03", silent_only=True)["silent_count"] == 0
    assert run(yard, "report overdue", as_of="2026-03-20", grace_days=30)["total_cents"] == 0
    assert run(yard, "report position", as_of="2026-03-20")["receivable_cents"] == 30000
    assert run(yard, "db verify") == {"checks": 13, "clean": True}


def test_missing_audit_day_is_disclosed(raw_connection, tmp_path, clock):
    from sliphaven.store.migrations import apply_migrations, load_migrations

    apply_migrations(raw_connection, clock=clock, migrations=load_migrations()[:48])
    raw_connection.execute(
        "INSERT INTO invoices (id,number,subject_kind,subject_id,period_start,period_end,"
        "status,issued_on,total_cents,paid_cents,created_at) VALUES "
        "('old','INV-1','contract','contract','2026-05-01','2026-06-01','void',"
        "'2026-05-31',1000,0,'2026-05-31T00:00:00+00:00')"
    )
    raw_connection.execute(
        "INSERT INTO invoice_lines (id,invoice_id,ordinal,kind,description,quantity_milli,"
        "unit_amount_cents,amount_cents) VALUES ('item','old',1,'berth','May',1000,1000,1000)"
    )
    raw_connection.execute(
        "INSERT INTO audit_events (id,at,actor,action,entity,entity_id,detail) VALUES "
        "('created','2026-05-31T00:00:00+00:00','ops','invoice.create','invoice','old',?)",
        ('{"lines":1}',),
    )
    raw_connection.commit()
    status, _, error = invoke_streams(
        flags("report revenue", month="2026-05"), db=tmp_path / "empty.db"
    )
    assert status == 0
    assert "Unknown day for void old" in error
    assert revenue(tmp_path / "empty.db", "2026-05") == 1000
    assert revenue(tmp_path / "empty.db", "2026-07") == 0


@pytest.mark.parametrize(("month", "number"), [(4, 24), (10, 29)])
def test_clock_change_days_do_not_repeat_a_bill_or_reading(cli_yard, desk_day, month, number):
    day = date(2026, month, number)
    desk_day(day)
    label = day.strftime("%Y-%m")
    contract = agreement(cli_yard, "TEST", "100", label + "-01", f"2026-{month + 1:02}-01")
    argv = flags("meter record", berth=cli_yard["berth"], contract=contract, on=day, kwh=0)
    ok(argv, db=cli_yard)
    assert invoke_streams(argv, db=cli_yard)[0] == 1
    assert run(cli_yard, "invoice run", month=label)["new_cents"] == 10000
    assert run(cli_yard, "invoice run", month=label)["new_cents"] == 0


def test_paid_increase_gets_its_own_grace_period(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    reading, number = bill(cli_yard)
    pay(cli_yard, number, "1280", "2026-05-31")
    desk_day(date(2026, 7, 1))
    assert correct(cli_yard, reading, 180) == 900
    assert run(cli_yard, "report overdue", as_of="2026-07-11", grace_days=10)["total_cents"] == 0
    assert run(cli_yard, "report overdue", as_of="2026-07-12", grace_days=10)["total_cents"] == 900
    desk_day(date(2026, 7, 21))
    assert (
        run(cli_yard, "invoice late-fee", number, rate_bps=3650, grace_days=10)["amount_cents"] == 9
    )


def test_partial_recovery_keeps_the_original_write_off(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    _, number = bill(cli_yard)
    run(cli_yard, "invoice write-off", number, amount="20", reason="temporary loss")

    def reports():
        return (
            run(cli_yard, "report write-offs", month="2026-05"),
            run(cli_yard, "report account", cli_yard["owner"], from_="2026-05-01", to="2026-05-31"),
        )

    before = reports()
    desk_day(date(2026, 7, 1))
    run(cli_yard, "invoice write-off", number, amount="5", reason="recovered", reverse=True)
    assert reports() == before
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 126500


def test_partial_cash_and_one_reversal(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    _, number = bill(cli_yard)
    first = pay(cli_yard, number, "100", "2026-05-31")
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 118000
    pay(cli_yard, number, "300", "2026-05-31")
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 88000
    desk_day(date(2026, 7, 2))
    run(cli_yard, "payment refund", invoice=number, amount="15", reason="duplicate")
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 89500
    run(cli_yard, "payment reverse", first, reason="bank returned")
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 99500
    assert run(cli_yard, "report takings", month="2026-05")["net_cents"] == 40000
    assert run(cli_yard, "report takings", month="2026-07")["net_cents"] == -10000
    assert run(cli_yard, "db verify")["clean"]


def test_correction_names_all_obstacles_and_recovers(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    reading, number = bill(cli_yard)
    desk_day(date(2026, 7, 1))
    run(cli_yard, "invoice write-off", number, amount="1275", reason="under review")
    run(cli_yard, "invoice dispute", number, reason="wrong reading")
    argv = flags("meter correct", reading, kwh=120, reason="verified dial", rebill=True)
    status, _, error = invoke_streams(argv, db=cli_yard)
    assert status == 1
    assert f"invoice resolve {number}" in error
    assert f"invoice write-off {number} --reverse --amount 1275.00" in error
    run(cli_yard, "invoice resolve", number, note="verified")
    run(cli_yard, "invoice write-off", number, reverse=True, amount="1275", reason="correction")
    assert correct(cli_yard, reading, 120) == -900
    assert run(cli_yard, "invoice show", number)["outstanding_cents"] == 127100


def test_backdated_receipt_uses_business_day_in_ledger(cli_yard, desk_day, tmp_path):
    desk_day(date(2026, 5, 31))
    _, number = bill(cli_yard)
    desk_day(date(2026, 7, 2))
    pay(cli_yard, number, "50", "2026-06-01")
    sheet = tmp_path / "ledger.csv"
    run(cli_yard, "export ledger", since="2026-06-01", until="2026-06-01", out=sheet)
    assert [line[:10] for line in sheet.read_text().splitlines()[1:]] == ["2026-06-01"] * 2


def test_two_readings_share_one_allowance_and_ladder(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    run(
        cli_yard,
        "plan add",
        code="ALLOWANCE",
        class_="medium",
        season="summer",
        unit="month",
        amount="1240",
        effective_from="2026-01-01",
        included_kwh=20,
        tier=["100:25", "open:30"],
    )
    ref = run(cli_yard, "contract create", **dict(seasonal_args(cli_yard), plan="ALLOWANCE"))["id"]
    run(cli_yard, "contract activate", ref)
    run(cli_yard, "meter record", contract=ref, berth=cli_yard["berth"], on="2026-05-10", kwh=50)
    reading = run(
        cli_yard, "meter record", contract=ref, berth=cli_yard["berth"], on="2026-05-31", kwh=120
    )["id"]
    assert run(cli_yard, "invoice run", month="2026-05")["new_cents"] == 126500
    desk_day(date(2026, 7, 5))
    assert correct(cli_yard, reading, 90) == -750
    assert correct(cli_yard, reading, 150) == 1650
    assert correct(cli_yard, reading, 150) == 0
    assert revenue(cli_yard, "2026-05") == 126500
    assert revenue(cli_yard, "2026-07") == 900


def test_charge_reversal_and_retyping_do_not_double_the_old_month(cli_yard, desk_day):
    desk_day(date(2026, 11, 20))
    agreement(cli_yard, "AUTUMN", "160", "2026-11-01", "2026-12-01")
    number = run(cli_yard, "invoice run", month="2026-11")["invoiced"][0]["number"]
    args = {"invoice": number, "kind": "power", "description": "extra use", "amount": "10"}
    for _ in range(2):
        run(cli_yard, "invoice charge", on="2026-11-20", **args)
    assert revenue(cli_yard, "2026-11") == 18000
    desk_day(date(2026, 12, 11))
    run(
        cli_yard,
        "invoice charge-reverse",
        invoice=number,
        amount="10",
        reason="wrong item",
        on="2026-12-11",
    )
    assert revenue(cli_yard, "2026-12") == -1000
    for kind, description, on in (
        ("power", "new description", "2026-11-20"),
        ("water", "extra use", "2026-11-20"),
        ("power", "extra use", "2026-11-19"),
    ):
        argv = flags(
            "invoice charge", invoice=number, kind=kind, description=description, amount="10", on=on
        )
        status, _, error = invoke_streams(argv, db=cli_yard)
        assert status == 1
        assert f"invoice charge --invoice {number} --kind {kind}" in error
        assert "--on 2026-12-11" in error
    run(cli_yard, "invoice charge", on="2026-12-11", **dict(args, kind="water"))
    assert (revenue(cli_yard, "2026-11"), revenue(cli_yard, "2026-12")) == (18000, 0)


def test_later_dispute_does_not_change_fee_preview_or_chase_list(cli_yard, desk_day):
    desk_day(date(2026, 5, 31))
    _, number = bill(cli_yard)

    def office(on):
        return (
            run(cli_yard, "report fee-accrual", on=on, rate_bps=3650, grace_days=0),
            run(cli_yard, "report reminders", on=on),
        )

    desk_day(date(2026, 6, 30))
    before = office("2026-06-30")
    desk_day(date(2026, 7, 1))
    run(cli_yard, "invoice dispute", number, reason="wrong reading")
    open_query = office("2026-07-01")
    assert office("2026-06-30") == before
    desk_day(date(2026, 7, 2))
    run(cli_yard, "invoice resolve", number, note="verified")
    assert office("2026-07-01") == open_query
