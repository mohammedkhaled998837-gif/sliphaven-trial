"""The rules a corrected meter reading follows, whichever meter it came from.

Power and water are the same problem twice: a figure keyed wrong, a month that may already be
billed, a bill that has to move by the same consumption at the rate it charged. The differences are
a column name, an invoice line kind and the word the office uses, so they live in one small
description here and the rules are written once.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.entities import MeterReading, WaterReading
from sliphaven.spec.enums import ChargeKind

MIN_REASON = 4


@dataclass(frozen=True, slots=True)
class ReadingSpec:
    """What one kind of meter reading is called in the tables, the trail and the bill.

    The statements are written out here rather than built from the names above: a query assembled
    from strings is the one shape a reader cannot check at a glance, and there are only two meters.
    """

    table: str
    entity: str
    quantity: str
    previous: str
    line_kind: ChargeKind
    action: str
    unit: str
    before_sql: str
    after_sql: str
    taken_sql: str
    corrected_sql: str
    report_sql: str


_POWER_NEIGHBOURS = (
    "SELECT kwh_milli AS amount, read_on FROM meter_readings WHERE berth_id = ?"
    " AND contract_id IS ? AND stay_id IS ? AND read_on "
)

_POWER_REPORT = """
    SELECT m.id AS id, m.read_on AS read_on, m.corrected_on AS corrected_on,
           m.kwh_milli AS now, m.previous_kwh_milli AS was,
           m.correct_reason AS correct_reason, m.rebill_cents AS rebill_cents,
           b.code AS berth_code, c.season AS contract_season, v.name AS vessel_name
      FROM meter_readings m
      JOIN berths b ON b.id = m.berth_id
      LEFT JOIN contracts c ON c.id = m.contract_id
      LEFT JOIN stays s ON s.id = m.stay_id
      LEFT JOIN vessels v ON v.id = s.vessel_id
     WHERE m.corrected_on IS NOT NULL AND m.corrected_on >= ? AND m.corrected_on < ?
     ORDER BY m.corrected_on, m.id
"""

_WATER_REPORT = """
    SELECT m.id AS id, m.read_on AS read_on, m.corrected_on AS corrected_on,
           m.litres AS now, m.previous_litres AS was,
           m.correct_reason AS correct_reason, m.rebill_cents AS rebill_cents,
           b.code AS berth_code, c.season AS contract_season, v.name AS vessel_name
      FROM water_readings m
      JOIN berths b ON b.id = m.berth_id
      LEFT JOIN contracts c ON c.id = m.contract_id
      LEFT JOIN stays s ON s.id = m.stay_id
      LEFT JOIN vessels v ON v.id = s.vessel_id
     WHERE m.corrected_on IS NOT NULL AND m.corrected_on >= ? AND m.corrected_on < ?
     ORDER BY m.corrected_on, m.id
"""

POWER = ReadingSpec(
    table="meter_readings",
    entity="meter_reading",
    quantity="kwh_milli",
    previous="previous_kwh_milli",
    line_kind=ChargeKind.POWER,
    action="meter",
    unit="kWh",
    before_sql=_POWER_NEIGHBOURS + "< ? ORDER BY read_on DESC LIMIT 1",
    after_sql=_POWER_NEIGHBOURS + "> ? ORDER BY read_on LIMIT 1",
    taken_sql="SELECT count(*) FROM meter_readings WHERE read_on >= ? AND read_on < ?",
    corrected_sql=(
        "SELECT count(*) FROM meter_readings WHERE corrected_on >= ? AND corrected_on < ?"
    ),
    report_sql=_POWER_REPORT,
)
WATER = ReadingSpec(
    table="water_readings",
    entity="water_reading",
    quantity="litres",
    previous="previous_litres",
    line_kind=ChargeKind.WATER,
    action="water",
    unit="litres",
    before_sql=(
        "SELECT litres AS amount, read_on FROM water_readings WHERE berth_id = ?"
        " AND contract_id IS ? AND stay_id IS ? AND read_on < ? ORDER BY read_on DESC LIMIT 1"
    ),
    after_sql=(
        "SELECT litres AS amount, read_on FROM water_readings WHERE berth_id = ?"
        " AND contract_id IS ? AND stay_id IS ? AND read_on > ? ORDER BY read_on LIMIT 1"
    ),
    taken_sql="SELECT count(*) FROM water_readings WHERE read_on >= ? AND read_on < ?",
    corrected_sql=(
        "SELECT count(*) FROM water_readings WHERE corrected_on >= ? AND corrected_on < ?"
    ),
    report_sql=_WATER_REPORT,
)

AnyReading = MeterReading | WaterReading


def quantity_of(reading: AnyReading, spec: ReadingSpec) -> int:
    """The figure on a reading, whichever column it lives in."""
    return int(getattr(reading, spec.quantity))


def check_reason(reason: str) -> str:
    """The reason, or a refusal that says how short it was."""
    from sliphaven.errors import ValidationError

    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "a correction needs a reason somebody can act on", given=clean, shortest=MIN_REASON
        )
    return clean


def check_day(on: date, clock: Clock) -> None:
    """A correction is a thing that happened, so it cannot be dated ahead of today."""
    from sliphaven.errors import ValidationError

    if on > clock.today():
        raise ValidationError("a correction cannot be dated after today", given=on.isoformat())


def neighbour(
    connection: sqlite3.Connection,
    spec: ReadingSpec,
    *,
    berth_id: str,
    contract_id: str | None,
    stay_id: str | None,
    read_on: date,
    before: bool,
) -> sqlite3.Row | None:
    """The reading on the same meter either side of one day, or nothing when there is none."""
    statement = spec.before_sql if before else spec.after_sql
    found: sqlite3.Row | None = connection.execute(
        statement, (berth_id, contract_id, stay_id, read_on.isoformat())
    ).fetchone()
    return found


def check_ladder(
    spec: ReadingSpec,
    given: int,
    *,
    before: sqlite3.Row | None,
    after: sqlite3.Row | None,
) -> None:
    """A meter counts up, so a figure outside its neighbours is a second typo."""
    if before is not None and int(before["amount"]) > given:
        raise ConflictError(
            "a reading cannot be lower than the one before it",
            given=given,
            previous=int(before["amount"]),
            previous_read_on=str(before["read_on"]),
        )
    if after is not None and int(after["amount"]) < given:
        raise ConflictError(
            "a reading cannot be higher than the one after it",
            given=given,
            following=int(after["amount"]),
            following_read_on=str(after["read_on"]),
        )


def billed_invoice(connection: sqlite3.Connection, reading: AnyReading) -> tuple[str, str] | None:
    """The issued invoice covering the reading's month, when one has already gone out."""
    window = month_bounds(reading.read_on.year, reading.read_on.month)
    subject = (
        ("contract", reading.contract_id)
        if reading.contract_id is not None
        else ("stay", reading.stay_id)
    )
    row = connection.execute(
        "SELECT number FROM invoices WHERE subject_kind = ? AND subject_id = ?"
        " AND period_start = ? AND status = 'issued'",
        (subject[0], subject[1], window.start.isoformat()),
    ).fetchone()
    return None if row is None else (str(row[0]), window.start.isoformat())


def _charged(connection: sqlite3.Connection, invoice_id: str, spec: ReadingSpec) -> tuple[int, int]:
    """What the invoice charged for this meter's kind: the quantity and the money."""
    row = connection.execute(
        "SELECT coalesce(sum(quantity_milli), 0) AS quantity,"
        " coalesce(sum(amount_cents), 0) AS amount FROM invoice_lines"
        " WHERE invoice_id = ? AND kind = ?",
        (invoice_id, spec.line_kind.value),
    ).fetchone()
    if row is None:
        return (0, 0)
    return (int(row[0]), int(row[1]))


def rebill_cents(
    connection: sqlite3.Connection, invoice_id: str, spec: ReadingSpec, moved: int
) -> int:
    """What a change in consumption is worth at the rate the invoice already charged."""
    quantity, amount = _charged(connection, invoice_id, spec)
    if quantity <= 0:
        raise RuleViolation(
            f"that invoice charged no metered {spec.unit}, so there is nothing to rebill",
            invoice=invoice_id,
        )
    moved_money = Decimal(moved) * Decimal(amount) / Decimal(quantity)
    return int(moved_money.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def adjust_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    cents: int,
    note: str,
    on: date,
    actor: str,
    spec: ReadingSpec,
) -> None:
    """Move an issued invoice by the corrected consumption, as a charge or a credit note."""
    from sliphaven.domain.invoicing.charges import add_charge
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository

    if cents > 0:
        add_charge(
            connection,
            clock,
            invoice_id,
            kind=spec.line_kind,
            description=note,
            amount=Money(cents),
            on=on,
            actor=actor,
        )
        return
    CreditNoteRepository(connection, clock).issue(
        invoice_id=invoice_id,
        amount=Money(-cents),
        reason=note,
        issued_on=on,
        actor=actor,
    )


def move_the_bill(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_number: str,
    *,
    spec: ReadingSpec,
    note: str,
    moved: int,
    on: date,
    actor: str,
) -> int:
    """Adjust the invoice the reading was billed on and say what it moved by."""
    row = connection.execute(
        "SELECT id, total_cents, paid_cents, credited_cents, written_off_cents FROM invoices"
        " WHERE number = ?",
        (invoice_number,),
    ).fetchone()
    if row is None:
        raise RuleViolation("that invoice is gone", invoice=invoice_number)
    outstanding = int(row[1]) - int(row[2]) - int(row[3]) - int(row[4])
    if outstanding <= 0:
        raise RuleViolation(
            "that invoice is settled, so the difference belongs to a refund",
            invoice=invoice_number,
        )
    cents = rebill_cents(connection, str(row[0]), spec, moved)
    if cents == 0:
        return 0
    adjust_invoice(
        connection,
        clock,
        str(row[0]),
        cents=cents,
        note=note,
        on=on,
        actor=actor,
        spec=spec,
    )
    return cents
