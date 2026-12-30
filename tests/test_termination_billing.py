"""The last day at the berth is chargeable even when the season ends early."""

from datetime import date, datetime, timezone

from click.testing import CliRunner

from sliphaven.cli.cmd_contract import terminate
from sliphaven.cli.context import AppContext
from sliphaven.clock import FixedClock
from sliphaven.config import Settings
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import Account, ContractStatus, RateUnit
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.suspensions import SuspensionRepository
from sliphaven.store.repositories.water import WaterReadingRepository
from tests import factories

JUNE = month_bounds(2026, 6)
LAST_DAY = FixedClock(datetime(2026, 6, 15, 12, tzinfo=timezone.utc))


def _end(connection, contract_id):
    app = AppContext(Settings.from_env({}), clock=LAST_DAY, actor="office", _connection=connection)
    result = CliRunner().invoke(terminate, [contract_id], obj=app)
    assert result.exit_code == 0, result.output


def test_termination_before_billing_keeps_used_days_once(connection, clock):
    yard = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(connection, clock, yard)
    _end(connection, contract.id)
    run = bill_contracts(connection, LAST_DAY, period=JUNE, actor="office")
    assert run.new_total.cents == 62_000  # 1240 * 15/30
    assert len(run.created) == 1
    assert bill_contracts(connection, LAST_DAY, period=JUNE, actor="office").new_total.is_zero
    july = bill_contracts(connection, LAST_DAY, period=month_bounds(2026, 7), actor="office")
    assert july.outcomes == ()
    assert len(InvoiceRepository(connection, clock).list_for_subject("contract", contract.id)) == 1


def test_termination_after_billing_only_credits_unused_berth_days(connection, clock):
    yard = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(connection, clock, yard)
    run = bill_contracts(connection, clock, period=JUNE, actor="office")
    assert run.new_total.cents == 124_000
    _end(connection, contract.id)
    _end(connection, contract.id)
    assert bill_contracts(connection, LAST_DAY, period=JUNE, actor="office").new_total.is_zero
    (invoice,) = InvoiceRepository(connection, clock).list_for_subject("contract", contract.id)
    assert invoice.total.cents == 124_000
    assert invoice.credited.cents == invoice.outstanding.cents == 62_000


def test_departure_does_not_reverse_metered_water_revenue(connection, clock):
    yard = factories.make_yard(connection, clock)
    plan = factories.make_plan(
        connection,
        clock,
        code="METERED",
        unit=RateUnit.MONTH,
        amount="1240.00",
        water_cents_per_m3=250,
    )
    contract = factories.make_yard_contract(connection, clock, yard, plan=plan)
    WaterReadingRepository(connection, clock).record(
        berth_id=contract.berth_id,
        contract_id=contract.id,
        read_on=JUNE.start,
        litres=2000,
        actor="office",
    )
    run = bill_contracts(connection, clock, period=JUNE, actor="office")
    assert run.new_total.cents == 124_500
    _end(connection, contract.id)
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.WATER_REVENUE).cents == -500
    assert ledger.balance(Account.BERTH_REVENUE).cents == -62_000
    assert ledger.balance(Account.RECEIVABLE).cents == 62_500
    assert sum(ledger.trial_balance().values()) == 0


def test_paid_month_leaves_only_the_unused_days_owed_back(connection, clock):
    yard = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(connection, clock, yard)
    run = bill_contracts(connection, clock, period=JUNE, actor="office")
    PaymentRepository(connection, clock).record(
        invoice_id=run.created[0].invoice_id,
        amount=run.new_total,
        method="cash",
        received_on=JUNE.start,
        reference=None,
        actor="office",
    )
    _end(connection, contract.id)
    (invoice,) = InvoiceRepository(connection, clock).list_for_subject("contract", contract.id)
    assert invoice.paid.cents == 124_000
    assert invoice.outstanding.cents == -62_000


def test_termination_counts_only_suspension_days_before_departure(connection, clock):
    yard = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(
        connection, clock, yard, status=ContractStatus.SUSPENDED
    )
    SuspensionRepository(connection, clock).add(
        contract_id=contract.id,
        period=DateRange(date(2026, 6, 13), date(2026, 6, 20)),
        reason="away",
        actor="office",
    )
    _end(connection, contract.id)
    run = bill_contracts(connection, LAST_DAY, period=JUNE, actor="office")
    assert run.new_total.cents == 49_600


def test_ending_a_draft_never_bills_it(connection, clock):
    yard = factories.make_monthly_yard(connection, clock)
    draft = factories.make_yard_contract(connection, clock, yard, status=ContractStatus.DRAFT)
    _end(connection, draft.id)
    assert bill_contracts(connection, LAST_DAY, period=JUNE, actor="office").outcomes == ()


def test_termination_preserves_an_unbilled_prior_month(connection, clock):
    yard = factories.make_monthly_yard(connection, clock)
    contract = factories.make_yard_contract(connection, clock, yard)
    _end(connection, contract.id)
    may = month_bounds(2026, 5)
    first = bill_contracts(connection, LAST_DAY, period=may, actor="office")
    assert first.new_total.cents == 124_000
    assert bill_contracts(connection, LAST_DAY, period=may, actor="office").new_total.is_zero
