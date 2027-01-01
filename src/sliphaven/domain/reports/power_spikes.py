"""Berths that used far more this month than they ever did before.

A meter that reads four times the berth's own history is one of two things: somebody left a heater
on through a cold snap, or the meter itself is failing and the next bill is going to be wrong. Both
are answered the same way, by looking at the berth before the invoice goes out, and neither shows up
in a marina-wide total, where one berth's spike is another berth's quiet month.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from statistics import median

from sliphaven.errors import ValidationError
from sliphaven.store.repositories.common import text

#: A berth needs this many readings before its own history says anything.
LEAST_READINGS = 4

#: How many times its own median a berth has to use before the reading is worth a look.
SPIKE_RATIO = 3.0

#: Small numbers swing wildly: 40 kWh against a median of 10 is not a story.
FLOOR_KWH = 60


@dataclass(frozen=True, slots=True)
class PowerSpike:
    """One berth's latest reading against everything it read before."""

    berth_id: str
    berth_code: str
    dock_code: str
    read_on: date
    kwh: int
    usual_kwh: float
    ratio: float
    readings: int


@dataclass(frozen=True, slots=True)
class SpikeReport:
    on: date
    rows: tuple[PowerSpike, ...]
    checked: int

    @property
    def count(self) -> int:
        return len(self.rows)

    def worst(self, limit: int = 5) -> tuple[PowerSpike, ...]:
        """The biggest jumps, which is what the office looks at first."""
        return tuple(sorted(self.rows, key=lambda row: -row.ratio)[:limit])


def _series(connection: sqlite3.Connection, on: date) -> dict[str, list[tuple[date, int]]]:
    """Every berth's readings, oldest first."""
    rows = connection.execute(
        """
        SELECT p.berth_id,p.read_on,p.used-coalesce((
          SELECT sum(delta) FROM dial_adjustments a WHERE a.id=p.id AND a.day>? AND a.conversion=0
        ),0) kwh_milli FROM power_intervals p
        WHERE p.read_on<=? AND coalesce(contract_id,stay_id) IS NOT NULL
         ORDER BY berth_id, read_on
        """,
        (on.isoformat(), on.isoformat()),
    ).fetchall()
    series: dict[str, list[tuple[date, int]]] = {}
    for row in rows:
        berth = text(row, "berth_id")
        series.setdefault(berth, []).append(
            (date.fromisoformat(text(row, "read_on")), int(row["kwh_milli"]) // 1000)
        )
    return series


def _places(connection: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    """Each berth's own code and the code of the dock it hangs off."""
    rows = connection.execute(
        """
        SELECT b.id AS berth_id, b.code AS berth_code, d.code AS dock_code
          FROM berths b
          JOIN docks d ON d.id = b.dock_id
        """
    ).fetchall()
    return {
        text(row, "berth_id"): (text(row, "berth_code"), text(row, "dock_code")) for row in rows
    }


def build_spike_report(
    connection: sqlite3.Connection, *, on: date, ratio: float = SPIKE_RATIO
) -> SpikeReport:
    """The berths whose latest reading is out of line with their own history."""
    if ratio < 1.5:
        raise ValidationError("a spike has to be at least half again the usual", given=ratio)
    series = _series(connection, on)
    candidates: list[tuple[str, date, int, float, int]] = []
    for berth_id, readings in series.items():
        if len(readings) < LEAST_READINGS:
            continue
        latest_on, latest_kwh = readings[-1]
        if latest_on > on:
            continue
        usual = float(median(kwh for _day, kwh in readings[:-1]))
        if latest_kwh < FLOOR_KWH or usual <= 0:
            continue
        if latest_kwh / usual >= ratio:
            candidates.append((berth_id, latest_on, latest_kwh, usual, len(readings)))
    places = _places(connection)
    rows = tuple(
        PowerSpike(
            berth_id=berth_id,
            berth_code=places.get(berth_id, ("?", "?"))[0],
            dock_code=places.get(berth_id, ("?", "?"))[1],
            read_on=read_on,
            kwh=kwh,
            usual_kwh=round(usual, 1),
            ratio=round(kwh / usual, 2),
            readings=count,
        )
        for berth_id, read_on, kwh, usual, count in candidates
    )
    return SpikeReport(
        on=on,
        rows=tuple(sorted(rows, key=lambda row: -row.ratio)),
        checked=sum(1 for readings in series.values() if len(readings) >= LEAST_READINGS),
    )
