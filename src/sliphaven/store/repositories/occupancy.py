"""Every window that occupies a berth, read in one query.

Availability needs contracts, stays and closures together. Asking per berth
would be a query per berth; this module asks once for the whole marina and
returns typed windows the domain can reason about.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import Audited, opt_text, text


@dataclass(frozen=True, slots=True)
class OccupancyWindow:
    """One claim on a berth, or on every berth of a dock."""

    kind: str
    ref_id: str
    berth_id: str | None
    dock_id: str | None
    period: DateRange
    status: str

    @property
    def is_blocking(self) -> bool:
        if self.kind in ("closure", "hold"):
            return True
        return self.status in ("active", "suspended", "planned", "checked_in")


class OccupancyRepository(Audited):
    def windows(self, period: DateRange) -> list[OccupancyWindow]:
        rows = self._rows(
            """
            SELECT 'contract' AS kind, id AS ref_id, berth_id, NULL AS dock_id,
                   start_date AS from_date, service_end AS to_date,
                   CASE WHEN status='terminated' THEN 'active' ELSE status END status
              FROM billable_contracts
             WHERE service_end > ? AND start_date < ? AND service_end>start_date
            UNION ALL
            SELECT 'stay', id, berth_id, NULL,
                   arrival_date, service_end,
                   CASE WHEN status='checked_out' THEN 'checked_in' ELSE status END
              FROM occupied_stays
             WHERE service_end > ? AND arrival_date < ? AND service_end>arrival_date
            UNION ALL
            SELECT 'closure', id, berth_id, dock_id,
                   start_date, end_date, 'closed'
              FROM closures
             WHERE end_date > ? AND start_date < ?
            UNION ALL
            SELECT 'hold', id, berth_id, NULL,
                   held_from, held_until, 'held'
              FROM berth_holds
             WHERE released_on IS NULL AND held_until > ? AND held_from < ?
             ORDER BY kind, berth_id
            """,
            (
                period.start.isoformat(),
                period.end.isoformat(),
                period.start.isoformat(),
                period.end.isoformat(),
                period.start.isoformat(),
                period.end.isoformat(),
                period.start.isoformat(),
                period.end.isoformat(),
            ),
        )
        return [
            OccupancyWindow(
                kind=text(row, "kind"),
                ref_id=text(row, "ref_id"),
                berth_id=opt_text(row, "berth_id"),
                dock_id=opt_text(row, "dock_id"),
                period=DateRange(
                    date.fromisoformat(text(row, "from_date")),
                    date.fromisoformat(text(row, "to_date")),
                ),
                status=text(row, "status"),
            )
            for row in rows
        ]
