"""The rules a corrected meter reading follows, whichever meter it came from.

Power and water are the same problem twice: a figure keyed wrong, a month that may already be
billed, a bill that has to move by the same consumption at the rate it charged. The differences are
a column name, an invoice line kind and the word the office uses, so they live in one small
description here and the rules are written once.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation
from sliphaven.money import Money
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
    taken_sql: str
    corrected_sql: str
    report_sql: str


_POWER_REPORT = """
    SELECT m.id AS id, m.read_on AS read_on, h.corrected_on AS corrected_on,
           h.now AS now, h.was AS was,
           h.actor AS actor,h.reason AS correct_reason, h.rebill_cents AS rebill_cents,
           b.code AS berth_code, c.season AS contract_season, v.name AS vessel_name
      FROM meter_readings m JOIN reading_changes h ON h.id=m.id
      JOIN berths b ON b.id = m.berth_id
      LEFT JOIN contracts c ON c.id = m.contract_id
      LEFT JOIN stays s ON s.id = m.stay_id
      LEFT JOIN vessels v ON v.id = s.vessel_id
     WHERE h.corrected_on IS NOT NULL AND h.corrected_on >= ? AND h.corrected_on < ?
     ORDER BY h.corrected_on, h.seq
"""

_WATER_REPORT = """
    SELECT m.id AS id, m.read_on AS read_on, h.corrected_on AS corrected_on,
           h.now AS now, h.was AS was,
           h.actor AS actor,h.reason AS correct_reason, h.rebill_cents AS rebill_cents,
           b.code AS berth_code, c.season AS contract_season, v.name AS vessel_name
      FROM water_readings m JOIN reading_changes h ON h.id=m.id
      JOIN berths b ON b.id = m.berth_id
      LEFT JOIN contracts c ON c.id = m.contract_id
      LEFT JOIN stays s ON s.id = m.stay_id
      LEFT JOIN vessels v ON v.id = s.vessel_id
     WHERE h.corrected_on IS NOT NULL AND h.corrected_on >= ? AND h.corrected_on < ?
     ORDER BY h.corrected_on, h.seq
"""

POWER = ReadingSpec(
    table="meter_readings",
    entity="meter_reading",
    quantity="kwh_milli",
    previous="previous_kwh_milli",
    line_kind=ChargeKind.POWER,
    action="meter",
    unit="kWh",
    taken_sql="SELECT count(*) FROM meter_readings WHERE read_on >= ? AND read_on < ?",
    corrected_sql=(
        "SELECT count(*) FROM reading_changes WHERE action='meter.correct'"
        " AND corrected_on >= ? AND corrected_on < ?"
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
    taken_sql="SELECT count(*) FROM water_readings WHERE read_on >= ? AND read_on < ?",
    corrected_sql=(
        "SELECT count(*) FROM reading_changes WHERE action='water.correct'"
        " AND corrected_on >= ? AND corrected_on < ?"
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


def _price(row: sqlite3.Row, spec: ReadingSpec, units: int) -> tuple[int, int]:
    """Use the same block boundaries and cent rounding as the first run."""
    from sliphaven.domain.pricing.power import bill_power
    from sliphaven.domain.pricing.water import bill_water
    from sliphaven.spec.entities import PowerTier

    terms = json.loads(row["terms"])
    if spec is WATER:
        amount = bill_water(units, terms["water"])
        if amount.is_zero and row["subject_kind"] == "stay":
            nights = (
                date.fromisoformat(row["period_end"]) - date.fromisoformat(row["period_start"])
            ).days
            return nights * int(terms["night"]), 0
        return amount.cents, units if terms["water"] else 0
    tiers = [
        PowerTier(plan_id=terms["plan"], ordinal=n, up_to_kwh_milli=end, cents_per_kwh=rate)
        for n, end, rate in terms["tiers"]
    ]
    if not tiers:
        return 0, 0
    bill = bill_power(units, tiers, included_kwh_milli=terms["included"])
    return bill.total.cents, sum(part.kwh_milli for part in bill.slices)


def rebill_cents(
    connection: sqlite3.Connection, invoice_id: str, spec: ReadingSpec, moved: int
) -> tuple[int, int]:
    """Reprice all readings. Exclude unrelated manual lines and general credits."""
    row = connection.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone()
    consumed = connection.execute(
        "SELECT sum(used) FROM dial_intervals WHERE utility=? "
        "AND coalesce(contract_id,stay_id)=? AND read_on>=? AND read_on<?",
        (spec.action, row["subject_id"], row["period_start"], row["period_end"]),
    ).fetchone()[0]
    total, quantity = _price(row, spec, int(consumed or 0) + moved)
    prior = connection.execute(
        "SELECT coalesce(sum(amount_cents-credited),0),coalesce(sum(quantity_milli),0)"
        " FROM money_movements WHERE invoice_id=? AND kind=?"
        " AND (event IN ('bill','meter') OR (event='credit' AND id IN "
        "(SELECT id FROM credit_notes WHERE revenue_kind IS NOT NULL)))",
        (invoice_id, spec.line_kind.value),
    ).fetchone()
    return total - int(prior[0]), abs(quantity - int(prior[1]))


def adjust_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    cents: int,
    quantity: int,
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
            metered=quantity,
            on=on,
            actor=actor,
        )
        return
    CreditNoteRepository(connection, clock).issue(
        invoice_id=invoice_id,
        amount=Money(-cents),
        revenue_kind=spec.line_kind,
        quantity_milli=quantity,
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
    from sliphaven.store.repositories.invoices import InvoiceRepository

    row = connection.execute("SELECT id FROM invoices WHERE number=?", (invoice_number,)).fetchone()
    invoice = InvoiceRepository(connection, clock).get(row[0])
    cents, quantity = rebill_cents(connection, invoice.id, spec, moved)
    steps = []
    if invoice.disputed:
        steps.append(f"disputed: invoice resolve {invoice_number} --note verified")
    if cents < 0 and -cents > (invoice.outstanding + invoice.paid).cents:
        if invoice.written_off.cents:
            steps.append(
                f"written off: invoice write-off {invoice_number} --reverse "
                f"--amount {invoice.written_off} --reason correction"
            )
        if -cents > (invoice.total - invoice.credited).cents:
            excess = Money(-cents) - (invoice.total - invoice.credited)
            steps.append(
                f"already credited: invoice show {invoice_number}. "
                f"If the previous credit included this reduction, offset the overlap with "
                f"invoice charge --invoice {invoice_number} --kind adjustment "
                f'--amount {excess} --description "Offset previous credit"'
            )
    if steps:
        raise RuleViolation("; ".join(steps) + f"; retry {spec.action} correct with --rebill")
    if cents == 0:
        return 0
    adjust_invoice(
        connection,
        clock,
        invoice.id,
        cents=cents,
        quantity=quantity,
        note=note,
        on=on,
        actor=actor,
        spec=spec,
    )
    return cents


def correct_intervals(
    connection: sqlite3.Connection,
    clock: Clock,
    reading: AnyReading,
    spec: ReadingSpec,
    value: int,
    *,
    on: date,
    actor: str,
    reason: str,
    rebill: bool,
    accept_legacy: bool,
) -> dict[str, int]:
    """One dial change adds to this interval and subtracts from the next, atomically."""
    rows = connection.execute(
        "SELECT p.*,i.number,i.id invoice_id,l.id legacy FROM dial_intervals p "
        "LEFT JOIN invoices i ON i.subject_id=coalesce(p.contract_id,p.stay_id) "
        "AND i.status='issued' AND i.period_start<=p.read_on AND i.period_end>p.read_on "
        "LEFT JOIN legacy_dial_bills l ON l.id=i.id "
        "WHERE p.id=? OR p.id=(SELECT next_id FROM dial_intervals WHERE id=? AND next_phase<>2) "
        "ORDER BY p.read_on,p.phase",
        (reading.id, reading.id),
    ).fetchall()
    if connection.execute(
        "SELECT 1 FROM dial_swaps WHERE utility=? AND berth_id=? AND swapped_on=?",
        (spec.action, reading.berth_id, reading.read_on.isoformat()),
    ).fetchone():
        raise ConflictError(
            f"swap readings are fixed. Review {spec.action} swaps "
            "and use invoice charge or invoice credit"
        )
    delta = value - quantity_of(reading, spec)
    bills: dict[str, int] = {}
    for row in rows:
        change = delta if row["id"] == reading.id else -delta
        number = row["number"]
        if number:
            if not rebill:
                raise ConflictError(
                    "that month is already billed; pass --rebill to move the invoice too",
                    invoice=number,
                )
            if row["legacy"]:
                reconcile_legacy(connection, row, spec, on, accept_legacy)
            bills[number] = bills.get(number, 0) + change
    return {
        number: move_the_bill(
            connection,
            clock,
            number,
            spec=spec,
            note=f"corrected {spec.action} reading of {reading.read_on.isoformat()}: {reason}",
            moved=change,
            on=on,
            actor=actor,
        )
        for number, change in bills.items()
    }


def reconcile_legacy(
    connection: sqlite3.Connection, row: sqlite3.Row, spec: ReadingSpec, on: date, accepted: bool
) -> None:
    """Retain old reports. Post the difference between summed dials and intervals once."""
    gaps = connection.execute(
        """
        SELECT p.id,p.used-sum(j.used) delta FROM invoices i
        JOIN dial_intervals p ON coalesce(p.contract_id,p.stay_id)=i.subject_id
        AND p.read_on>=i.period_start AND p.read_on<i.period_end
        JOIN usage_journal j ON j.id=p.id WHERE i.id=? AND p.utility=?
        GROUP BY p.id HAVING delta<>0
    """,
        (row["invoice_id"], spec.action),
    ).fetchall()
    if not gaps:
        return
    if not accepted:
        number = row["number"]
        raise ConflictError(
            f"{number} used the old sum of dial figures. "
            "Repricing the whole period can also credit earlier double counting. "
            f"Review invoice show {number} and retry with --rebill --accept-legacy"
        )
    connection.executemany(
        "INSERT INTO dial_adjustments(id,day,delta,conversion) VALUES(?,?,?,1)",
        [(gap["id"], on.isoformat(), gap["delta"]) for gap in gaps],
    )
