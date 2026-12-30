"""Date ranges with one consistent convention: start inclusive, end exclusive.

Half-open ranges make occupancy arithmetic exact. Two stays that share a
departure and an arrival day do not overlap, which is what a marina means by
"the berth is free when the boat leaves that morning". Every overlap, night
count and proration in Sliphaven is derived from that single convention.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.errors import ValidationError


def parse_date(text: str) -> date:
    """Parse an ISO date, refusing anything else including datetimes."""
    if not isinstance(text, str):
        raise ValidationError("a date must be given as text", given=repr(text))
    raw = text.strip()
    if len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        raise ValidationError("a date must be written as YYYY-MM-DD", given=text)
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError("that date does not exist", given=text) from exc


@dataclass(frozen=True, slots=True)
class DateRange:
    """A half-open date range: ``start`` belongs to it, ``end`` does not."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if not isinstance(self.start, date) or not isinstance(self.end, date):
            raise ValidationError("a range needs two dates")
        if self.end < self.start:
            raise ValidationError(
                "a range cannot end before it starts",
                start=self.start.isoformat(),
                end=self.end.isoformat(),
            )

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    @property
    def nights(self) -> int:
        """Nights in a stay are days in the range: arrival night to departure."""
        return self.days

    def contains(self, day: date) -> bool:
        return self.start <= day < self.end

    def overlaps(self, other: DateRange) -> bool:
        if self.days == 0 or other.days == 0:
            return False
        return self.start < other.end and other.start < self.end

    def overlap_days(self, other: DateRange) -> int:
        latest_start = max(self.start, other.start)
        earliest_end = min(self.end, other.end)
        return max(0, (earliest_end - latest_start).days)

    def intersection(self, other: DateRange) -> DateRange | None:
        latest_start = max(self.start, other.start)
        earliest_end = min(self.end, other.end)
        if earliest_end <= latest_start:
            return None
        return DateRange(latest_start, earliest_end)

    def shift(self, days: int) -> DateRange:
        if isinstance(days, bool) or not isinstance(days, int):
            raise ValidationError("a shift must be a whole number of days", given=repr(days))
        delta = timedelta(days=days)
        return DateRange(self.start + delta, self.end + delta)

    def covers(self, other: DateRange) -> bool:
        return self.start <= other.start and other.end <= self.end

    def __str__(self) -> str:
        return f"{self.start.isoformat()}..{self.end.isoformat()}"


def parse_month(text: str) -> DateRange:
    """Parse ``YYYY-MM`` into the month's half-open range."""
    if not isinstance(text, str):
        raise ValidationError("a month must be given as text", given=repr(text))
    raw = text.strip()
    parts = raw.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) not in (1, 2):
        raise ValidationError("a month must be written as YYYY-MM", given=text)
    try:
        year, month = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValidationError("a month must be written as YYYY-MM", given=text) from exc
    return month_bounds(year, month)


def month_bounds(year: int, month: int) -> DateRange:
    """The calendar month as a half-open range."""
    if not 1 <= month <= 12:
        raise ValidationError("month must be between 1 and 12", given=month)
    if not 1900 <= year <= 2999:
        raise ValidationError("year is outside the supported range", given=year)
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return DateRange(start, end)


def days_in_month(year: int, month: int) -> int:
    return month_bounds(year, month).days


def season_bounds(day: date) -> tuple[str, DateRange]:
    """The operating season that contains ``day``.

    Northern-hemisphere marina convention: the summer season runs 1 May to
    31 October, the winter season 1 November to 30 April. Seasons are half-open
    ranges so a boat arriving on 1 November is a winter contract.
    """
    if not isinstance(day, date):
        raise ValidationError("a season needs a date", given=repr(day))
    if 5 <= day.month <= 10:
        return "summer", DateRange(date(day.year, 5, 1), date(day.year, 11, 1))
    if day.month >= 11:
        return "winter", DateRange(date(day.year, 11, 1), date(day.year + 1, 5, 1))
    return "winter", DateRange(date(day.year - 1, 11, 1), date(day.year, 5, 1))
