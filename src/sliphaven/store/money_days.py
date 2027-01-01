"""Shared projections of signed postings. Windows are half open."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.periods import DateRange

# Keep original documents available for references, even after a later void.
_WINDOW = """
WITH boundaries(first_day,after_last,cutoff) AS (VALUES(?,?,?)),
dated_ledger AS (
 SELECT l.* FROM ledger_entries l CROSS JOIN boundaries
 WHERE posted_on>=first_day AND posted_on<after_last AND posted_on<=cutoff
), deposit_moves AS (
 SELECT d.*, CASE WHEN d.kind IN ('received','restored') THEN amount_cents
                  ELSE -amount_cents END AS change_cents
 FROM owner_deposits d CROSS JOIN boundaries
 WHERE moved_on>=first_day AND moved_on<after_last AND moved_on<=cutoff
), fuel_moves AS (
 SELECT f.* FROM fuel_movements f CROSS JOIN boundaries
 WHERE moved_on>=first_day AND moved_on<after_last AND moved_on<=cutoff
), store_moves AS (
 SELECT s.* FROM store_movements s CROSS JOIN boundaries
 WHERE moved_on>=first_day AND moved_on<after_last AND moved_on<=cutoff
), dated_fees AS (
 SELECT f.* FROM invoice_late_fees f CROSS JOIN boundaries
 WHERE charged_on>=first_day AND charged_on<after_last AND charged_on<=cutoff
), dated_waivers AS (
 SELECT w.* FROM fee_waivers w CROSS JOIN boundaries
 WHERE waived_on>=first_day AND waived_on<after_last AND waived_on<=cutoff
), movements AS (
 SELECT m.*, i.number,i.subject_kind,i.subject_id,i.issued_on,
        json_extract(i.terms,'$.owner') AS owner_id,
        json_extract(i.terms,'$.berth') AS berth_id
 FROM money_movements m JOIN invoices i ON i.id=m.invoice_id
 CROSS JOIN boundaries
 WHERE m.day>=first_day AND m.day<after_last AND m.day<=cutoff
), balances AS (
 SELECT invoice_id AS id,number,owner_id,berth_id,subject_kind,subject_id,issued_on,
        sum(amount_cents) AS total_cents,sum(paid) AS paid_cents,
        sum(credited) AS credited_cents,sum(written) AS written_off_cents,
        sum(amount_cents-paid-credited-written) AS outstanding,
        sum(CASE WHEN kind='late_fee' THEN amount_cents ELSE 0 END) AS fees,
        sum(CASE WHEN event='refund' THEN -paid ELSE 0 END) AS refunded,
        max(CASE WHEN event='payment' THEN day END) AS last_paid_on
 FROM movements GROUP BY invoice_id
)
"""


def movements(
    connection: sqlite3.Connection,
    query: str,
    period: DateRange | None = None,
    *,
    through: date | None = None,
    params: tuple[object, ...] = (),
) -> list[sqlite3.Row]:
    """Query individual movements or per-invoice balances using one date boundary."""
    start, end = (period.start, period.end) if period else (date.min, date.max)
    return connection.execute(
        _WINDOW + query,
        (start.isoformat(), end.isoformat(), (through or date.max).isoformat(), *params),
    ).fetchall()


def contract_balances(
    connection: sqlite3.Connection, on: date
) -> tuple[dict[str, int], dict[str, int]]:
    """Outstanding bills and deposits held at close of business."""
    owed = {
        row["subject_id"]: row["owed"]
        for row in movements(
            connection,
            "SELECT subject_id,sum(outstanding) owed FROM balances "
            "WHERE subject_kind='contract' GROUP BY subject_id",
            through=on,
        )
    }
    held = {
        row["contract_id"]: row["held"]
        for row in movements(
            connection,
            "SELECT contract_id,sum(change_cents) held FROM deposit_moves GROUP BY contract_id",
            through=on,
        )
    }
    return owed, held


def open_amounts(
    connection: sqlite3.Connection,
    on: date,
    *,
    by_issue: bool = False,
    invoice_id: str | None = None,
) -> dict[str, list[tuple[date, str, int]]]:
    """Open portions, oldest first. A utility reduction undoes its own increases first.

    The billing period controls historical reports. Grace periods start at actual issue
    for the original lines and at posting for later additions.
    """
    rows = movements(
        connection,
        """
        SELECT invoice_id,day,issued_on,kind,event,sum(amount_cents) charge,
         sum(credited) credit,sum(paid+written) settled
        FROM movements WHERE (? IS NULL OR invoice_id=?)
        GROUP BY invoice_id,day,event,kind ORDER BY day,charge DESC
        """,
        through=on,
        params=(invoice_id, invoice_id),
    )
    charges: dict[str, list[tuple[date, str, int]]] = {}
    settled: dict[str, int] = {}
    for row in rows:
        key = row["invoice_id"]
        parts = charges.setdefault(key, [])
        day = row["issued_on"] if by_issue and row["event"] == "bill" else row["day"]
        if row["charge"] > 0:
            parts.append((date.fromisoformat(day), row["kind"], row["charge"]))
        credit = row["credit"]
        if credit and row["kind"] in ("water", "power", "late_fee"):
            credit = _reduce(parts, row["kind"], credit)
        settled[key] = settled.get(key, 0) + row["settled"] + credit - min(row["charge"], 0)
    result: dict[str, list[tuple[date, str, int]]] = {}
    for key, parts in charges.items():
        left = settled[key]
        for charged, kind, amount in sorted(parts):
            applied = min(left, amount)
            left -= applied
            if amount > applied:
                result.setdefault(key, []).append((charged, kind, amount - applied))
    return result


def _reduce(parts: list[tuple[date, str, int]], kind: str, cents: int) -> int:
    for ix in reversed(range(len(parts))):
        day, item, amount = parts[ix]
        if item == kind:
            take = min(cents, amount)
            parts[ix] = (day, item, amount - take)
            cents -= take
            if not cents:
                break
    return cents
