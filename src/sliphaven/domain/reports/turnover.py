"""How long boats actually stay.

A booked stay and a real stay are two different numbers: boats leave early, and
boats ask for a few more nights. The gap between what was booked and what was
used is what tells the office whether its nightly minimum is priced right and
whether a berth sits empty on the day a boat leaves sooner than planned.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class ClassTurnover:
    berth_class: BerthClass
    stays: int
    booked_nights: int
    used_nights: int

    @property
    def average_nights(self) -> Decimal:
        if self.stays == 0:
            return Decimal(0)
        return (Decimal(self.used_nights) / Decimal(self.stays)).quantize(Decimal("0.01"))

    @property
    def difference(self) -> int:
        return self.used_nights - self.booked_nights


@dataclass(frozen=True, slots=True)
class TurnoverReport:
    period: DateRange
    by_class: tuple[ClassTurnover, ...]
    early: int
    late: int

    @property
    def stays(self) -> int:
        return sum(row.stays for row in self.by_class)

    @property
    def booked_nights(self) -> int:
        return sum(row.booked_nights for row in self.by_class)

    @property
    def used_nights(self) -> int:
        return sum(row.used_nights for row in self.by_class)

    @property
    def average_nights(self) -> Decimal:
        if self.stays == 0:
            return Decimal(0)
        return (Decimal(self.used_nights) / Decimal(self.stays)).quantize(Decimal("0.01"))


def build_turnover_report(connection: sqlite3.Connection, period: DateRange) -> TurnoverReport:
    """Nights booked against nights used, for the stays that left in the period."""
    rows = connection.execute(
        "SELECT b.berth_class AS berth_class, s.arrival_date AS arrival, "
        "s.departure_date AS departure, s.checked_out_on AS left_on "
        "FROM stays s JOIN berths b ON b.id = s.berth_id "
        "WHERE s.status = 'checked_out' AND s.checked_out_on >= ? AND s.checked_out_on < ?",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    counts: dict[BerthClass, list[int]] = {}
    early = 0
    late = 0
    for row in rows:
        berth_class = BerthClass.parse(text(row, "berth_class"))
        arrival = date.fromisoformat(text(row, "arrival"))
        departure = date.fromisoformat(text(row, "departure"))
        left_on = date.fromisoformat(text(row, "left_on"))
        booked = max(0, (departure - arrival).days)
        used = max(0, (left_on - arrival).days)
        bucket = counts.setdefault(berth_class, [0, 0, 0])
        bucket[0] += 1
        bucket[1] += booked
        bucket[2] += used
        if used < booked:
            early += 1
        elif used > booked:
            late += 1
    by_class = tuple(
        ClassTurnover(
            berth_class=berth_class,
            stays=bucket[0],
            booked_nights=bucket[1],
            used_nights=bucket[2],
        )
        for berth_class, bucket in sorted(
            counts.items(), key=lambda pair: list(BerthClass).index(pair[0])
        )
    )
    return TurnoverReport(period=period, by_class=by_class, early=early, late=late)
