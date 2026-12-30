"""The accounts to look at before the season is renewed.

Arrears say how much an owner owes. They do not say how long it has been owed, whether a payment
plan was agreed, or whether the owner is disputing the bill rather than ignoring it. This report
reads those three together: the owner who is three months behind and silent is a different decision
from the one who is three months behind with a plan and a dispute open.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class Watched:
    """One owner, what is owed, how old it is, and what they have already done about it."""

    owner_id: str
    owner_name: str
    owed: Money
    oldest_days: int
    open_invoices: int
    on_plan: bool
    disputing: int

    @property
    def age_band(self) -> str:
        """The bucket the oldest unpaid invoice falls in, which is how the office talks about it."""
        if self.oldest_days >= 90:
            return "90+"
        if self.oldest_days >= 60:
            return "61-90"
        if self.oldest_days >= 30:
            return "31-60"
        return "0-30"

    @property
    def answering(self) -> bool:
        """Whether the owner has engaged: a plan in place or a bill they are disputing."""
        return self.on_plan or self.disputing > 0

    @property
    def silent(self) -> bool:
        """Behind, old, and nothing on the record to say they are dealing with it."""
        return self.oldest_days >= 60 and not self.answering


@dataclass(frozen=True, slots=True)
class Watchlist:
    on: date
    rows: tuple[Watched, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def owed(self) -> Money:
        return Money.sum(row.owed for row in self.rows)

    @property
    def silent(self) -> tuple[Watched, ...]:
        return tuple(row for row in self.rows if row.silent)

    def by_band(self) -> dict[str, int]:
        """How many accounts sit in each age band."""
        totals: dict[str, int] = {}
        for row in self.rows:
            totals[row.age_band] = totals.get(row.age_band, 0) + 1
        return dict(sorted(totals.items()))


def build_watchlist(connection: sqlite3.Connection, *, on: date) -> Watchlist:
    """Every owner with money outstanding, worst first: oldest debt, then the largest."""
    rows = connection.execute(
        """
        SELECT o.id AS owner_id, o.name AS owner_name,
               COALESCE(SUM(i.total_cents - i.paid_cents), 0) AS owed,
               MIN(i.issued_on) AS oldest,
               COUNT(*) AS open_invoices,
               SUM(CASE WHEN i.disputed_on IS NOT NULL THEN 1 ELSE 0 END) AS disputing
          FROM invoices i
          JOIN contracts c ON c.id = i.subject_id AND i.subject_kind = 'contract'
          JOIN owners o ON o.id = c.owner_id
         WHERE i.status = 'issued' AND i.total_cents > i.paid_cents
         GROUP BY o.id, o.name
         HAVING owed > 0
         ORDER BY owed DESC
        """
    ).fetchall()
    planned = {
        text(row, "owner_id")
        for row in connection.execute(
            """
            SELECT DISTINCT c.owner_id AS owner_id
              FROM payment_plans p
              JOIN invoices i ON i.id = p.invoice_id
              JOIN contracts c ON c.id = i.subject_id AND i.subject_kind = 'contract'
             WHERE p.cancelled_on IS NULL
            """
        ).fetchall()
    }
    found = []
    for row in rows:
        oldest = opt_text(row, "oldest")
        days = (on - date.fromisoformat(oldest)).days if oldest else 0
        found.append(
            Watched(
                owner_id=text(row, "owner_id"),
                owner_name=text(row, "owner_name"),
                owed=Money(integer(row, "owed")),
                oldest_days=max(days, 0),
                open_invoices=integer(row, "open_invoices"),
                on_plan=text(row, "owner_id") in planned,
                disputing=integer(row, "disputing"),
            )
        )
    return Watchlist(
        on=on,
        rows=tuple(sorted(found, key=lambda item: (-item.oldest_days, -item.owed.cents))),
    )
