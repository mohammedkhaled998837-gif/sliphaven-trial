"""Berths whose meters have not been read, and what that costs the marina.

Power is the one charge the marina cannot invent: it comes off a reading. A contract that has run
for a month with no reading is a month of electricity the marina gave away, and the boats it
happened on are the ones the dock has to visit before the month is billed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.money import Money
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class UnreadMeter:
    """One running contract and the last day its berth was read."""

    contract_id: str
    owner_name: str
    berth_code: str
    last_read_on: date | None
    included_kwh_milli: int

    def days_since(self, on: date) -> int:
        """Days since the meter was last read, or since the contract began when it never was."""
        if self.last_read_on is None:
            return 0
        return max(0, (on - self.last_read_on).days)


@dataclass(frozen=True, slots=True)
class MeterGapReport:
    on: date
    days: int
    rows: tuple[UnreadMeter, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def never_read(self) -> tuple[UnreadMeter, ...]:
        return tuple(row for row in self.rows if row.last_read_on is None)

    @property
    def included_kwh_milli(self) -> int:
        """The allowance sitting on these berths, which is what a missing reading puts at risk."""
        return sum(row.included_kwh_milli for row in self.rows)


_UNREAD = (
    "SELECT c.id AS contract_id, o.name AS owner_name, b.code AS berth_code, "
    "       (SELECT max(m.read_on) FROM power_intervals m "
    "         WHERE m.read_on <= ? AND m.contract_id = c.id "
    "       ) AS last_read_on, "
    "       coalesce(p.power_included_kwh_milli, 0) AS included_kwh_milli "
    "FROM contract_terms c "
    "JOIN owners o ON o.id = c.owner_id "
    "JOIN berths b ON b.id = (SELECT u.berth_id FROM berth_use u "
    "  WHERE u.id = c.id AND u.from_date <= ? ORDER BY u.from_date DESC LIMIT 1) "
    "LEFT JOIN rate_plans p ON p.id = c.rate_plan_id "
    "WHERE ? BETWEEN c.since AND c.until_day AND c.start_date <= ? AND c.agreed_end > ? "
    "ORDER BY b.code"
)


def build_meter_gap(connection: sqlite3.Connection, *, on: date, days: int = 31) -> MeterGapReport:
    """Running contracts whose meter has not been read for ``days``, worst first."""
    rows = connection.execute(_UNREAD, (on.isoformat(),) * 5).fetchall()
    cutoff = on - timedelta(days=days)
    unread: list[UnreadMeter] = []
    for row in rows:
        last = opt_text(row, "last_read_on")
        last_read = date.fromisoformat(last) if last else None
        if last_read is not None and last_read > cutoff:
            continue
        unread.append(
            UnreadMeter(
                contract_id=text(row, "contract_id"),
                owner_name=text(row, "owner_name"),
                berth_code=text(row, "berth_code"),
                last_read_on=last_read,
                included_kwh_milli=integer(row, "included_kwh_milli"),
            )
        )
    unread.sort(key=lambda found: (found.last_read_on is not None, found.last_read_on or date.min))
    return MeterGapReport(on=on, days=days, rows=tuple(unread))


def unread_value(rows: tuple[UnreadMeter, ...], cents_per_kwh: int) -> Money:
    """What the allowance on the unread berths would be worth at the marina's own tariff."""
    milli = sum(row.included_kwh_milli for row in rows)
    return Money(milli * cents_per_kwh // 1000)
