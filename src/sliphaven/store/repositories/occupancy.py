"""Every window that occupies a berth, read in one query.

Availability needs contracts, stays and closures together. Asking per berth
would be a query per berth; this module asks once for the whole marina and
returns typed windows the domain can reason about.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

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
    note: str = ""

    @property
    def is_blocking(self) -> bool:
        if self.kind in ("closure", "hold"):
            return True
        return self.status in ("active", "suspended", "planned", "checked_in")


def _still_here(row: sqlite3.Row, today: date) -> str:
    """Which boat overstays, and the command that puts its berth free."""
    boat = opt_text(row, "late_boat")
    if boat is None:
        return ""
    return (
        f"{boat} was due out on {text(row, 'booked_until')} and is still there. When it has left: "
        f"sliphaven stay checkout {text(row, 'ref_id')} --on {today.isoformat()}"
    )


class OccupancyRepository(Audited):
    def windows(self, period: DateRange, *, due_today: bool = False) -> list[OccupancyWindow]:
        """Every claim that touches the period, each on the berth it had on its own days.

        A boat that should have left and is still checked in holds its berth through today.
        One that is due out today counts as gone, unless ``due_today`` asks for the water as it is.
        """
        today = self._clock.today()
        tomorrow = today + timedelta(days=1)
        late = tomorrow if due_today else today
        rows = self._rows(
            """
            WITH used AS (
                SELECT u.*,
                       u.status='checked_in' AND u.booked_until < ? AS overdue,
                       CASE WHEN u.status='checked_in' AND u.booked_until < ?
                            THEN min(u.here_until, max(u.to_date, ?)) ELSE u.to_date END AS ends
                  FROM berth_use u
            )
            SELECT used.kind AS kind, used.id AS ref_id, used.berth_id AS berth_id,
                   NULL AS dock_id, from_date, ends AS to_date,
                   CASE used.status WHEN 'terminated' THEN 'active'
                        WHEN 'checked_out' THEN 'checked_in' ELSE used.status END AS status,
                   CASE WHEN overdue AND here_until > ? THEN v.name END AS late_boat,
                   booked_until
              FROM used JOIN vessels v ON v.id = used.vessel_id
             WHERE ends > ? AND from_date < ? AND ends > from_date
            UNION ALL
            SELECT 'closure', id, berth_id, dock_id,
                   start_date, end_date, 'closed', NULL, NULL
              FROM closures
             WHERE end_date > ? AND start_date < ?
            UNION ALL
            SELECT 'hold', id, berth_id, NULL,
                   held_from, held_until, 'held', NULL, NULL
              FROM berth_holds
             WHERE released_on IS NULL AND held_until > ? AND held_from < ?
             ORDER BY kind, berth_id
            """,
            (
                late.isoformat(),
                late.isoformat(),
                tomorrow.isoformat(),
                today.isoformat(),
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
                note=_still_here(row, today),
            )
            for row in rows
        ]
