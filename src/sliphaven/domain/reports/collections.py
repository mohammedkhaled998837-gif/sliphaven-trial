"""What a month's billing came to, and what of it has been settled.

The office asks one question at the end of a month: we billed this much, how much
of it did we actually get? The answer is not the cash report, because money that
arrived this month may be paying last month's invoice, and it is not the aging
report, because that one asks how old the debt is rather than which billing it
belongs to.

This report follows the invoices raised for one month's periods. Everything that
settles one of them is counted against it, whenever it happened: payments,
credit notes and write-offs, plus what is still owed. The identity the arithmetic
has to satisfy is written down as a property, because a report that silently
fails to add up is worse than no report.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sliphaven.domain.reports.series import month_windows
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class Collections:
    """One month's billing, and every way it has been settled so far."""

    period: DateRange
    billed: Money
    late_fees: Money
    collected: Money
    credited: Money
    written_off: Money
    still_owed: Money
    refunded: Money = field(default_factory=Money.zero)

    @property
    def charged(self) -> Money:
        """What the invoices for that month came to, fees included."""
        return self.billed + self.late_fees

    @property
    def settled(self) -> Money:
        """Everything that has reduced or discharged those invoices."""
        return self.collected + self.credited + self.written_off + self.still_owed

    @property
    def balances(self) -> bool:
        """True when every cent charged is accounted for."""
        return self.charged == self.settled

    @property
    def collected_share(self) -> Decimal:
        """The fraction of the billing that arrived as money, 0 when nothing was billed."""
        if self.charged.is_zero:
            return Decimal(0)
        return Decimal(self.collected.cents) / Decimal(self.charged.cents)


def _total(connection: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> Money:
    row = connection.execute(sql, params).fetchone()
    return Money(integer(row, "total"))


#: One aggregate per way an invoice gets settled, and the day that settles it.
_SETTLEMENTS: tuple[tuple[str, str, str], ...] = (
    (
        "collected",
        "SELECT coalesce(sum(p.amount_cents), 0) AS total FROM payments p",
        "p.received_on",
    ),
    (
        "credited",
        "SELECT coalesce(sum(c.amount_cents), 0) AS total FROM credit_notes c",
        "c.issued_on",
    ),
    (
        "written_off",
        "SELECT coalesce(sum(w.amount_cents), 0) AS total FROM write_offs w",
        "w.written_on",
    ),
    (
        "refunded",
        "SELECT coalesce(sum(r.amount_cents), 0) AS total FROM refunds r",
        "r.refunded_on",
    ),
)


def _settled(
    connection: sqlite3.Connection,
    query: str,
    day_column: str,
    window: tuple[str, str],
    as_of: date | None,
) -> Money:
    """One settlement total for the month, up to ``as_of`` when a day is given."""
    alias = day_column.split(".", 1)[0]
    sql = (
        f"{query} JOIN invoices i ON i.id = {alias}.invoice_id"
        " WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ?"
    )
    params: tuple[object, ...] = window
    if as_of is not None:
        sql += f" AND {day_column} <= ?"
        params = (*window, as_of.isoformat())
    return _total(connection, sql, params)


def build_collections(
    connection: sqlite3.Connection, period: DateRange, *, as_of: date | None = None
) -> Collections:
    """The billing for one month's periods, and what settled it by a day.

    Without ``as_of`` the settlements are everything recorded since, which is what
    the office wants today. With it, only the money that had arrived by that day
    counts, so the position at a month's end can be read after the fact.
    """
    window = (period.start.isoformat(), period.end.isoformat())
    billed = _total(
        connection,
        "SELECT coalesce(sum(l.amount_cents), 0) AS total FROM invoice_lines l"
        " JOIN invoices i ON i.id = l.invoice_id"
        " WHERE i.status = 'issued' AND l.kind <> 'late_fee'"
        " AND i.period_start >= ? AND i.period_start < ?",
        window,
    )
    late_fees = _total(
        connection,
        "SELECT coalesce(sum(l.amount_cents), 0) AS total FROM invoice_lines l"
        " JOIN invoices i ON i.id = l.invoice_id"
        " WHERE i.status = 'issued' AND l.kind = 'late_fee'"
        " AND i.period_start >= ? AND i.period_start < ?",
        window,
    )
    settled = {
        name: _settled(connection, query, column, window, as_of)
        for name, query, column in _SETTLEMENTS
    }
    collected = settled["collected"] - settled["refunded"]
    if as_of is None:
        still_owed = _total(
            connection,
            "SELECT coalesce(sum(i.total_cents - i.paid_cents - i.credited_cents"
            " - i.written_off_cents), 0) AS total FROM invoices i"
            " WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ?",
            window,
        )
    else:
        # At a past date the invoice totals are today's, so the balance is what the
        # month charged less what had settled it by then. The identity then holds by
        # construction rather than by a reconciliation nobody can see.
        still_owed = (
            billed + late_fees - settled["collected"] - settled["credited"] - settled["written_off"]
        )
    return Collections(
        period=period,
        billed=billed,
        late_fees=late_fees,
        collected=collected,
        credited=settled["credited"],
        written_off=settled["written_off"],
        refunded=settled["refunded"],
        still_owed=still_owed,
    )


def build_collection_series(
    connection: sqlite3.Connection, *, ending: DateRange, months: int
) -> tuple[Collections, ...]:
    """The same report for a run of months, oldest first, ending with ``ending``.

    A single month answers "how did that billing do"; a run of them shows whether
    collection is getting slower, which one month cannot say.
    """
    return tuple(
        build_collections(connection, window) for window in month_windows(months, ending=ending)
    )


@dataclass(frozen=True, slots=True)
class CollectionTotals:
    """The series added up, which is what a season's collection came to."""

    months: tuple[Collections, ...]

    @property
    def billed(self) -> Money:
        return Money.sum(found.billed for found in self.months)

    @property
    def late_fees(self) -> Money:
        return Money.sum(found.late_fees for found in self.months)

    @property
    def collected(self) -> Money:
        return Money.sum(found.collected for found in self.months)

    @property
    def credited(self) -> Money:
        return Money.sum(found.credited for found in self.months)

    @property
    def written_off(self) -> Money:
        return Money.sum(found.written_off for found in self.months)

    @property
    def still_owed(self) -> Money:
        return Money.sum(found.still_owed for found in self.months)

    @property
    def balances(self) -> bool:
        """True when every month balances, which is the only way the total can."""
        return all(found.balances for found in self.months)

    @property
    def collected_share(self) -> Decimal:
        charged = self.billed + self.late_fees
        if charged.is_zero:
            return Decimal(0)
        return Decimal(self.collected.cents) / Decimal(charged.cents)


@dataclass(frozen=True, slots=True)
class OwnerCollection:
    """One owner's part of a month's billing."""

    owner_name: str
    billed: Money
    late_fees: Money
    collected: Money
    credited: Money
    written_off: Money
    still_owed: Money

    @property
    def charged(self) -> Money:
        return self.billed + self.late_fees

    @property
    def settled(self) -> Money:
        return self.collected + self.credited + self.written_off + self.still_owed

    @property
    def balances(self) -> bool:
        return self.charged == self.settled


def collections_by_owner(
    connection: sqlite3.Connection, period: DateRange, *, as_of: date | None = None
) -> tuple[OwnerCollection, ...]:
    """The month's billing split by owner, largest amount still owed first.

    One query rather than one per owner: the parts have to add up to the month's
    total, and separate queries can drift apart when a row moves between them. With
    ``as_of`` the settlements recorded after that day are added back to the balance,
    which is how a month-end position is read without rewriting the invoice totals.
    """
    after = (as_of or date.max).isoformat()
    rows = connection.execute(
        """
        WITH per_invoice AS (
            SELECT i.id AS id, o.name AS owner_name,
                   coalesce(sum(CASE WHEN l.kind <> 'late_fee' THEN l.amount_cents END), 0)
                     AS billed,
                   coalesce(sum(CASE WHEN l.kind = 'late_fee' THEN l.amount_cents END), 0)
                     AS late_fees,
                   i.total_cents - i.paid_cents - i.credited_cents - i.written_off_cents
                     AS owed_now,
                   (SELECT coalesce(sum(p.amount_cents), 0) FROM payments p
                     WHERE p.invoice_id = i.id AND p.received_on > ?) AS paid_after,
                   (SELECT coalesce(sum(c.amount_cents), 0) FROM credit_notes c
                     WHERE c.invoice_id = i.id AND c.issued_on > ?) AS credited_after,
                   (SELECT coalesce(sum(w.amount_cents), 0) FROM write_offs w
                     WHERE w.invoice_id = i.id AND w.written_on > ?) AS written_after,
                   i.paid_cents AS paid, i.credited_cents AS credited,
                   i.written_off_cents AS written_off
              FROM invoices i
              JOIN owners o ON o.id = coalesce(
                     (SELECT c.owner_id FROM contracts c
                       WHERE i.subject_kind = 'contract' AND c.id = i.subject_id),
                     (SELECT s.owner_id FROM stays s
                       WHERE i.subject_kind = 'stay' AND s.id = i.subject_id))
              LEFT JOIN invoice_lines l ON l.invoice_id = i.id
             WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ?
             GROUP BY i.id
        )
        SELECT owner_name,
               sum(billed) AS billed,
               sum(late_fees) AS late_fees,
               sum(paid - paid_after) AS collected,
               sum(credited - credited_after) AS credited,
               sum(written_off - written_after) AS written_off,
               sum(owed_now + paid_after + credited_after + written_after) AS still_owed
          FROM per_invoice
         GROUP BY owner_name
        """,
        (after, after, after, period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    found = [
        OwnerCollection(
            owner_name=text(row, "owner_name"),
            billed=Money(integer(row, "billed")),
            late_fees=Money(integer(row, "late_fees")),
            collected=Money(integer(row, "collected")),
            credited=Money(integer(row, "credited")),
            written_off=Money(integer(row, "written_off")),
            still_owed=Money(integer(row, "still_owed")),
        )
        for row in rows
    ]
    return tuple(sorted(found, key=lambda owner: -owner.still_owed.cents))


@dataclass(frozen=True, slots=True)
class DockCollection:
    """One dock's part of a month's billing, so a marina can see which pontoon earns."""

    dock_name: str
    invoices: int
    billed: Money
    collected: Money
    still_owed: Money


def collections_by_dock(
    connection: sqlite3.Connection, period: DateRange, *, as_of: date | None = None
) -> tuple[DockCollection, ...]:
    """The month's billing split by dock, largest amount still owed first.

    A marina prices by dock and repairs by dock, so the money has to be readable that way too.
    The rows add up to the month's total because they come from one query over the same lines
    the owner split uses.
    """
    after = (as_of or date.max).isoformat()
    rows = connection.execute(
        """
        WITH per_invoice AS (
            SELECT i.id AS id, d.name AS dock_name,
                   coalesce(sum(l.amount_cents), 0) AS billed,
                   i.total_cents - i.paid_cents - i.credited_cents - i.written_off_cents
                     AS owed_now,
                   (SELECT coalesce(sum(p.amount_cents), 0) FROM payments p
                     WHERE p.invoice_id = i.id AND p.received_on > ?) AS paid_after,
                   (SELECT coalesce(sum(c.amount_cents), 0) FROM credit_notes c
                     WHERE c.invoice_id = i.id AND c.issued_on > ?) AS credited_after,
                   (SELECT coalesce(sum(w.amount_cents), 0) FROM write_offs w
                     WHERE w.invoice_id = i.id AND w.written_on > ?) AS written_after,
                   i.paid_cents AS paid
              FROM invoices i
              JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
              JOIN berths b ON b.id = c.berth_id
              JOIN docks d ON d.id = b.dock_id
              LEFT JOIN invoice_lines l ON l.invoice_id = i.id
             WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ?
             GROUP BY i.id
        )
        SELECT dock_name,
               count(*) AS invoices,
               sum(billed) AS billed,
               sum(paid - paid_after) AS collected,
               sum(owed_now + paid_after + credited_after + written_after) AS still_owed
          FROM per_invoice
         GROUP BY dock_name
        """,
        (after, after, after, period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    found = [
        DockCollection(
            dock_name=text(row, "dock_name"),
            invoices=integer(row, "invoices"),
            billed=Money(integer(row, "billed")),
            collected=Money(integer(row, "collected")),
            still_owed=Money(integer(row, "still_owed")),
        )
        for row in rows
    ]
    return tuple(sorted(found, key=lambda dock: -dock.still_owed.cents))


def dock_collection_series(
    connection: sqlite3.Connection, *, ending: DateRange, months: int
) -> list[tuple[str, tuple[DockCollection, ...]]]:
    """The dock split repeated backwards from a month, oldest first.

    One month answers which pontoon owed what; the series answers whether a pontoon is getting
    worse. Each month is read from its own period bounds, so a month with no invoice shows as a
    month with no rows rather than borrowing its neighbour's.
    """

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    year, month = ending.start.year, ending.start.month
    wanted: list[DateRange] = []
    for _ in range(months):
        wanted.append(month_bounds(year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    wanted.reverse()
    return [
        (period.start.strftime("%Y-%m"), collections_by_dock(connection, period))
        for period in wanted
    ]
