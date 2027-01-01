"""What a proposed closure would disturb.

Before a walkway is closed for piling work, the office needs the list of boats
that would be affected and whether any of them are already afloat. The preview
reads the same occupancy windows the availability rules use, so what it shows is
what the closure would actually block.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class AffectedClaim:
    kind: str
    reference: str
    berth_id: str
    period: DateRange
    status: str
    afloat: bool


@dataclass(frozen=True, slots=True)
class ClosureImpact:
    period: DateRange
    scope: str
    claims: tuple[AffectedClaim, ...]

    @property
    def afloat(self) -> tuple[AffectedClaim, ...]:
        return tuple(claim for claim in self.claims if claim.afloat)


def preview_closure(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    period: DateRange,
    berth_id: str | None = None,
    dock_id: str | None = None,
) -> ClosureImpact:
    if (berth_id is None) == (dock_id is None):
        raise ValidationError("a closure preview covers exactly one berth or one dock")
    rows = connection.execute(
        """
        SELECT 'contract' AS kind, c.id AS reference, c.berth_id AS berth_id,
               c.start_date AS from_date, c.agreed_end AS to_date, c.agreed_status AS status
          FROM contract_terms c JOIN berths b ON b.id = c.berth_id
         WHERE ? BETWEEN c.since AND c.until_day AND c.agreed_end > ? AND c.start_date < ?
           AND (? IS NULL OR c.berth_id = ?)
           AND (? IS NULL OR b.dock_id = ?)
        UNION ALL
        SELECT 'stay', s.id, s.berth_id, s.arrival_date, s.departure_date, s.status
          FROM stays s JOIN berths b ON b.id = s.berth_id
         WHERE s.status IN ('planned', 'checked_in')
           AND s.departure_date > ? AND s.arrival_date < ?
           AND (? IS NULL OR s.berth_id = ?)
           AND (? IS NULL OR b.dock_id = ?)
         ORDER BY kind, berth_id
        """,
        (
            date.fromordinal(period.end.toordinal() - 1).isoformat(),
            period.start.isoformat(),
            period.end.isoformat(),
            berth_id,
            berth_id,
            dock_id,
            dock_id,
            period.start.isoformat(),
            period.end.isoformat(),
            berth_id,
            berth_id,
            dock_id,
            dock_id,
        ),
    ).fetchall()
    claims = tuple(
        AffectedClaim(
            kind=text(row, "kind"),
            reference=text(row, "reference"),
            berth_id=text(row, "berth_id"),
            period=DateRange(
                date.fromisoformat(text(row, "from_date")),
                date.fromisoformat(text(row, "to_date")),
            ),
            status=text(row, "status"),
            afloat=text(row, "status") == "checked_in",
        )
        for row in rows
    )
    return ClosureImpact(
        period=period,
        scope=f"berth {berth_id}" if berth_id else f"dock {dock_id}",
        claims=claims,
    )
