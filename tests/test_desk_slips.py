"""The slips a busy desk makes: the wrong berth, the wrong day, the code off the walkway.

Each of these used to go in and only show up on the owner's bill.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.allocation import allocate_payment
from sliphaven.domain.berth_swap import swap_contracts
from sliphaven.domain.bulk_payments import parse_payment_sheet, post_payments
from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.importing.payments import import_payments
from sliphaven.domain.importing.readings import import_readings
from sliphaven.domain.importing.water import import_water
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.meter_swap import swap_water
from sliphaven.domain.move import move_contract, move_stay
from sliphaven.domain.reports.day_board import build_day_board
from sliphaven.domain.reports.departures import build_departure_report
from sliphaven.domain.reports.statement import owner_balances
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Contract, Stay
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.credit_notes import CreditNoteRepository
from sliphaven.store.repositories.deposits import DepositRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.water import WaterReadingRepository
from tests import factories
from tests.cli_runner import invoke_json, invoke_streams, ok
from tests.cli_yard import live_contract, short_stay_args

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


def on(day: int, month: int = 5) -> FixedClock:
    return FixedClock(datetime(2026, month, day, 9, tzinfo=timezone.utc))


@pytest.fixture()
def berths(connection: sqlite3.Connection, clock: FixedClock):
    """Two boats on season contracts on A1 and A2, and an empty A3."""
    stack = factories.make_monthly_yard(connection, clock)
    first = factories.make_yard_contract(connection, clock, stack, period=MAY)
    codes = {"A1": stack["berth"]}
    for code in ("A2", "A3"):
        codes[code] = factories.make_berth(connection, clock, stack["dock"], code=code)
    owner = factories.make_owner(connection, clock, name="B. Sander")
    vessel = factories.make_vessel(connection, clock, owner, name="Gull", registration="US-2")
    second = factories.make_contract(
        connection,
        clock,
        owner=owner,
        vessel=vessel,
        berth=codes["A2"],
        plan=stack["plan"],
        period=MAY,
    )
    return {**codes, "first": first, "second": second, "stack": stack}


def read(connection: sqlite3.Connection, berth, day: int, amount: int, **whose: str) -> None:
    """One power and one water reading, as the dock hand would type them."""
    at = on(28)
    MeterRepository(connection, at).record(
        berth_id=berth.id, read_on=date(2026, 5, day), kwh_milli=amount, actor="ops", **whose
    )
    WaterReadingRepository(connection, at).record(
        berth_id=berth.id, read_on=date(2026, 5, day), litres=amount, actor="ops", **whose
    )


def test_a_dial_on_another_berth_is_refused_with_the_right_one(connection, berths) -> None:
    contract: Contract = berths["first"]
    for repository, amount in (
        (MeterRepository(connection, on(28)), {"kwh_milli": 999_000}),
        (WaterReadingRepository(connection, on(28)), {"litres": 900_000}),
    ):
        with pytest.raises(ValidationError, match=r"lay on berth A1 on 2026-05-06.*--berth A1"):
            repository.record(
                berth_id=berths["A3"].id,
                read_on=date(2026, 5, 6),
                contract_id=contract.id,
                actor="ops",
                **amount,
            )


def test_after_a_move_each_day_belongs_to_the_berth_of_that_day(connection, berths) -> None:
    contract: Contract = berths["first"]
    move_contract(
        connection, on(10), contract.id, berths["A3"].id, FitPolicy(), tide_mm=0, actor="ops"
    )
    with pytest.raises(ValidationError, match="berth A1 on 2026-05-09"):
        read(connection, berths["A3"], 9, 5, contract_id=contract.id)
    with pytest.raises(ValidationError, match="berth A3 on 2026-05-11"):
        read(connection, berths["A1"], 11, 5, contract_id=contract.id)
    read(connection, berths["A1"], 9, 40, contract_id=contract.id)
    read(connection, berths["A1"], 10, 44, contract_id=contract.id)
    read(connection, berths["A3"], 10, 7, contract_id=contract.id)
    read(connection, berths["A3"], 11, 9, contract_id=contract.id)


def test_a_visitor_who_was_moved_is_read_where_they_lay(connection, clock, berths) -> None:
    plan = factories.make_plan(connection, clock)
    vessel = factories.make_vessel(
        connection, clock, berths["stack"]["owner"], name="Tern", registration="US-3"
    )
    stays = StayRepository(connection, clock)
    spare = factories.make_berth(connection, clock, berths["stack"]["dock"], code="A4")
    stay: Stay = stays.create(
        owner_id=berths["stack"]["owner"].id,
        vessel_id=vessel.id,
        berth_id=berths["A3"].id,
        period=DateRange(date(2026, 5, 2), date(2026, 5, 9)),
        rate_plan_id=plan.id,
        liveaboard=False,
        actor="ops",
    )
    stays.set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    move_stay(connection, on(5), stay.id, spare.id, FitPolicy(), actor="ops")
    with pytest.raises(ValidationError, match="that stay lay on berth A3 on 2026-05-04"):
        read(connection, spare, 4, 5, stay_id=stay.id)
    read(connection, berths["A3"], 4, 5, stay_id=stay.id)


def test_the_clipboard_finds_the_boat_that_was_there_that_day(
    connection, berths, tmp_path: Path
) -> None:
    contract: Contract = berths["first"]
    move_contract(
        connection, on(10), contract.id, berths["A3"].id, FitPolicy(), tide_mm=0, actor="ops"
    )
    for importer, unit, table in (
        (import_readings, "kwh", "meter_readings"),
        (import_water, "litres", "water_readings"),
    ):
        path = tmp_path / f"{unit}.csv"
        path.write_text(
            f"berth,date,{unit}\nA1,2026-05-08,12\nA3,2026-05-12,4\nA3,2026-05-08,9\n",
            encoding="utf-8",
        )
        result = importer(connection, on(28), path, actor="ops")
        assert result.created_count == 2
        assert [(row.line, row.reason) for row in result.failures] == [
            (4, "nothing was on that berth on that day")
        ]
        owners = {row[0] for row in connection.execute(f"SELECT contract_id FROM {table}")}
        assert owners == {contract.id}


def test_the_day_two_boats_trade_berths_is_not_guessed(connection, berths, tmp_path: Path) -> None:
    swap_contracts(
        connection,
        on(10),
        berths["first"].id,
        berths["second"].id,
        FitPolicy(),
        tide_mm=0,
        actor="ops",
    )
    path = tmp_path / "dials.csv"
    path.write_text("berth,date,kwh\nA1,2026-05-10,12\nA1,2026-05-09,8\n", encoding="utf-8")
    result = import_readings(connection, on(28), path, actor="ops")
    assert result.created_count == 1
    assert "another took it on that day" in result.failures[0].reason


def test_a_dial_changed_before_the_move_closes_on_the_boat_that_used_it(connection, berths) -> None:
    move_contract(
        connection,
        on(10),
        berths["first"].id,
        berths["A3"].id,
        FitPolicy(),
        tide_mm=0,
        actor="ops",
    )
    reading = swap_water(
        connection,
        on(28),
        berths["A1"].id,
        date(2026, 5, 8),
        closing=70,
        opening=0,
        old_serial="W-1",
        new_serial="W-2",
        reason="leaking",
        actor="ops",
    )
    row = connection.execute("SELECT contract_id FROM water_readings WHERE id=?", (reading,))
    assert row.fetchone()[0] == berths["first"].id


def test_a_deposit_stays_on_the_account_in_the_months_after(connection, clock, berths) -> None:
    deposits = DepositRepository(connection, clock)
    contract_id = berths["first"].id
    for kind, amount, day in (
        ("received", "500.00", date(2026, 5, 2)),
        ("refunded", "120.00", date(2026, 7, 3)),
    ):
        deposits.record(
            contract_id=contract_id,
            kind=kind,
            amount=Money.parse(amount),
            moved_on=day,
            actor="ops",
        )
    held = []
    for month in (4, 5, 6, 7, 8):
        period = DateRange(date(2026, month, 1), date(2026, month + 1, 1))
        rows = owner_balances(connection, clock, period)
        held.append(str(Money.sum(row.deposit_held for row in rows)))
    assert held == ["0.00", "500.00", "500.00", "380.00", "380.00"]


@pytest.fixture()
def june_bill(connection: sqlite3.Connection, berths):
    """Two bills for May that went out on 3 June."""
    bill_contracts(connection, on(3, 6), period=MAY, actor="ops")
    return InvoiceRepository(connection, on(3, 6)).list_for_subject("contract", berths["first"].id)[
        0
    ]


def test_no_money_reaches_a_bill_before_it_was_issued(
    connection, berths, june_bill, tmp_path: Path
) -> None:
    early, clock, ten = date(2026, 6, 2), on(20, 6), Money.parse("10.00")
    statement = tmp_path / "bank.csv"
    statement.write_text(
        f"date,amount,reference\n2026-06-02,10.00,{june_bill.number}\n", encoding="utf-8"
    )
    sheet = parse_payment_sheet(
        f"invoice,amount,method,received_on,reference\n{june_bill.number},10.00,cash,2026-06-02,\n"
    )
    invoices = InvoiceRepository(connection, clock)
    attempts = [
        lambda: PaymentRepository(connection, clock).record(
            invoice_id=june_bill.id,
            amount=ten,
            method="cash",
            received_on=early,
            reference=None,
            actor="ops",
        ),
        lambda: allocate_payment(
            connection,
            clock,
            berths["stack"]["owner"].id,
            ten,
            received_on=early,
            method="cash",
            reference=None,
            actor="ops",
        ),
        lambda: post_payments(connection, clock, sheet, actor="ops", dry_run=True),
        lambda: post_payments(connection, clock, sheet, actor="ops"),
        lambda: CreditNoteRepository(connection, clock).issue(
            invoice_id=june_bill.id, amount=ten, reason="goodwill", issued_on=early, actor="ops"
        ),
        lambda: invoices.write_off(
            june_bill.id, ten, reason="given up", written_on=early, actor="ops"
        ),
    ]
    for attempt in attempts:
        with pytest.raises(ValidationError, match=r"was issued on 2026-06-03.*--on 2026-06-03"):
            attempt()
    result = import_payments(connection, clock, statement, actor="ops")
    assert result.created_count == 0
    assert "was issued on 2026-06-03" in result.failures[0].reason
    assert invoices.get(june_bill.id).outstanding == june_bill.total


def test_money_on_the_day_of_the_bill_goes_in_and_a_rehearsal_leaves_nothing(
    connection, june_bill
) -> None:
    clock = on(20, 6)
    sheet = parse_payment_sheet(
        f"invoice,amount,method,received_on,reference\n{june_bill.number},10.00,cash,2026-06-03,\n"
    )
    invoices = InvoiceRepository(connection, clock)
    assert post_payments(connection, clock, sheet, actor="ops", dry_run=True).dry_run
    assert invoices.get(june_bill.id).paid.is_zero
    assert connection.execute("SELECT count(*) FROM payments").fetchone()[0] == 0
    post_payments(connection, clock, sheet, actor="ops")
    assert invoices.get(june_bill.id).paid == Money.parse("10.00")


def test_a_past_day_shows_the_boats_that_were_here_then(connection, clock, berths) -> None:
    stays = StayRepository(connection, clock)
    vessel = factories.make_vessel(
        connection, clock, berths["stack"]["owner"], name="Tern", registration="US-3"
    )
    stay = stays.create(
        owner_id=berths["stack"]["owner"].id,
        vessel_id=vessel.id,
        berth_id=berths["A3"].id,
        period=DateRange(date(2026, 5, 2), date(2026, 5, 5)),
        rate_plan_id=factories.make_plan(connection, clock).id,
        liveaboard=False,
        actor="ops",
    )
    stays.set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")

    def board(day: int) -> tuple[list[str], list[str], list[str]]:
        when = date(2026, 5, day)
        found = build_day_board(connection, clock, when, FitPolicy())
        late = build_departure_report(connection, on=when, window_days=1)
        return (
            [item.id for item in found.in_house],
            [item.id for item in found.leaving],
            [row.leaves_on.isoformat() for row in late.rows if row.kind == "stay"],
        )

    before = [board(day) for day in (3, 6)]
    assert before == [([stay.id], [], []), ([stay.id], [stay.id], ["2026-05-05"])]
    stays.check_out(stay.id, date(2026, 5, 7), actor="ops")
    assert board(3) == ([stay.id], [], [])
    assert board(6)[1] == [stay.id]
    assert board(7) == ([], [], [])


def test_the_code_on_the_walkway_works_wherever_a_berth_is_asked_for(cli_yard) -> None:
    db = cli_yard["db"]
    contract = live_contract(db, cli_yard)
    assert "berth A1" in ok(["berth", "show", "A1"], db=db)
    ok(["berth", "remeasure", "A2", "--length", "14"], db=db)
    assert "moved to A2" in ok(["contract", "move", contract, "--berth", "A2"], db=db)
    assert invoke_json(["report", "berth-history", "A2"], db=db)[1]["contracts"] == 1
    window = ["--start", "2026-07-01", "--end", "2026-07-03"]
    assert " A2 " in ok(["closure", "impact", "--berth", "A2", *window], db=db)
    ok(["closure", "add", "--berth", "A1", *window, "--reason", "dredging"], db=db)
    later = ["--start", "2027-07-01", "--end", "2027-07-02"]
    ok(["closure", "add", "--dock", "A", *later, "--reason", "new piles"], db=db)
    assert " A1 " in ok(["closure", "list"], db=db)
    ok(["work", "add", "replace the cleat", "--berth", "A1"], db=db)
    assert invoke_json(["work", "list", "--berth", "A1"], db=db)[1]["count"] == 1
    assert invoke_json(["work", "list", "--berth", "A2"], db=db)[1]["count"] == 0
    status, _out, errors = invoke_streams(["berth", "show", "Z9"], db=db)
    assert (status, "no berth with that id or code" in errors) == (2, True)


def test_the_desk_is_told_about_a_newer_tariff_and_uncharged_days(cli_yard) -> None:
    from tests.cli_runner import flags
    from tests.cli_yard import seasonal_args

    db = cli_yard["db"]
    args = seasonal_args(cli_yard)
    assert "replaces it" not in ok(flags("contract create", **args), db=db)
    ok(
        ["plan", "revise", str(args["plan"]), "--from", str(args["start"]), "--amount", "1300"],
        db=db,
    )
    assert "replaces it from" in ok(flags("contract create", **args), db=db)
    ok(flags("stay create", **short_stay_args(cli_yard)), db=db)
    stay = invoke_json(["stay", "list"], db=db)[1]["stays"][0]["id"]
    ok(["stay", "checkin", stay], db=db)
    said = ok(["stay", "checkout", stay, "--on", "2026-06-06"], db=db)
    assert "2 day(s) past the booked departure were not charged" in said
