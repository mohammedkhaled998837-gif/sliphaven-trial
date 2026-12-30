"""What the marina holds against what it is owed, owner by owner.

A deposit is the owner's money and an unpaid invoice is the marina's, and the two are usually
reported apart. Read together they say who the marina would have to pay if the boat left today and
who it would still be chasing, which is the difference between a deposit that covers a debt and a
deposit that only looks like one.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.domain.reports.deposits import deposits_held
from sliphaven.money import Money


@dataclass(frozen=True, slots=True)
class OwnerExposure:
    """One owner's deposits and debts, side by side."""

    owner_id: str
    owner_name: str
    held: Money
    owed: Money

    @property
    def net(self) -> Money:
        """What the marina would hand back, or still chase, if the boat left today."""
        return self.held - self.owed

    @property
    def exposed(self) -> bool:
        """True when the debt is bigger than the deposit behind it."""
        return self.owed.cents > self.held.cents


@dataclass(frozen=True, slots=True)
class ExposureReport:
    rows: tuple[OwnerExposure, ...]

    @property
    def held(self) -> Money:
        return Money.sum(row.held for row in self.rows)

    @property
    def owed(self) -> Money:
        return Money.sum(row.owed for row in self.rows)

    @property
    def net(self) -> Money:
        return self.held - self.owed

    @property
    def exposed(self) -> tuple[OwnerExposure, ...]:
        return tuple(row for row in self.rows if row.exposed)

    @property
    def uncovered(self) -> Money:
        """The part of the debt that no deposit stands behind."""
        return Money.sum(row.owed - row.held for row in self.rows if row.exposed)


_OWED = (
    "SELECT o.id AS owner_id, o.name AS owner_name, "
    "       coalesce(sum(i.total_cents - i.paid_cents - i.credited_cents "
    "                    - i.written_off_cents), 0) AS owed "
    "FROM owners o "
    "LEFT JOIN contracts c ON c.owner_id = o.id "
    "LEFT JOIN stays s ON s.owner_id = o.id "
    "LEFT JOIN invoices i ON i.status = 'issued' "
    "  AND ((i.subject_kind = 'contract' AND i.subject_id = c.id) "
    "    OR (i.subject_kind = 'stay' AND i.subject_id = s.id)) "
    "GROUP BY o.id, o.name"
)


def build_exposure_report(connection: sqlite3.Connection) -> ExposureReport:
    """Every owner's held deposits against what they still owe."""
    held: dict[str, Money] = {}
    names: dict[str, str] = {}
    for deposit in deposits_held(connection):
        held[deposit.owner_id] = held.get(deposit.owner_id, Money.zero()) + deposit.held
        names[deposit.owner_id] = deposit.owner_name
    rows: list[OwnerExposure] = []
    for row in connection.execute(_OWED).fetchall():
        owner_id = str(row["owner_id"])
        rows.append(
            OwnerExposure(
                owner_id=owner_id,
                owner_name=names.get(owner_id, str(row["owner_name"])),
                held=held.pop(owner_id, Money.zero()),
                owed=Money(int(row["owed"])),
            )
        )
    for owner_id, amount in held.items():
        rows.append(
            OwnerExposure(
                owner_id=owner_id,
                owner_name=names.get(owner_id, owner_id),
                held=amount,
                owed=Money.zero(),
            )
        )
    rows.sort(key=lambda found: (-found.net.cents, found.owner_name))
    return ExposureReport(rows=tuple(rows))
