"""Every meter change in a window, so a bill that jumps can be explained.

A month billed across two meters is the question the office gets in the post: the figure on the
bill does not match anything the owner can read off the pillar, because the pillar has a different
meter on it now. This lists the changes in a window with both serials and the reading on each side,
which is the whole answer, and totals the consumption the old meters were closed at.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.spec.entities import MeterSwap
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.meter_swaps import MeterSwapRepository

#: A window wider than this is a year of meters, not a question about one bill.
LONGEST_WINDOW_DAYS = 400


@dataclass(frozen=True, slots=True)
class MeterChangeRow:
    """One change, with the berth code the office knows rather than its id."""

    swap: MeterSwap
    berth_code: str

    @property
    def closing_kwh(self) -> int:
        return self.swap.closing_kwh_milli // 1000

    @property
    def opening_kwh(self) -> int:
        return self.swap.opening_kwh_milli // 1000


@dataclass(frozen=True, slots=True)
class MeterSwapReport:
    """The changes in a window and what they add up to."""

    start: date
    end: date
    rows: tuple[MeterChangeRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def berths(self) -> int:
        return len({row.swap.berth_id for row in self.rows})

    @property
    def closed_kwh(self) -> int:
        return sum(row.closing_kwh for row in self.rows)


def build_meter_swap_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
    berth_id: str | None = None,
) -> MeterSwapReport:
    """The meter changes recorded between two days, oldest first."""
    if end <= start:
        raise ValidationError("a window has to end after it starts", given=f"{start}..{end}")
    if (end - start).days > LONGEST_WINDOW_DAYS:
        raise ValidationError(
            "that window is longer than a year of meters",
            given=(end - start).days,
            longest=LONGEST_WINDOW_DAYS,
        )
    swaps = MeterSwapRepository(connection, clock).between(start, end, berth_id=berth_id)
    berths = BerthRepository(connection, clock)
    rows = tuple(
        MeterChangeRow(swap=swap, berth_code=berths.get(swap.berth_id).code) for swap in swaps
    )
    return MeterSwapReport(start=start, end=end, rows=rows)
