"""The months a series covers, worked out once.

Every trend in the reports walks back from a month it ends on: refunds, waivers, disputes, takings,
deposits, collections. Each of them used to carry its own copy of the walk, and a copy is where an
off-by-one hides. The walk lives here so a series is a list of windows and nothing else.
"""

from __future__ import annotations

from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange, month_bounds


def month_windows(months: int, *, ending: DateRange) -> list[DateRange]:
    """``months`` calendar months ending with the month ``ending`` starts in, oldest first."""
    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    year, month = ending.start.year, ending.start.month
    wanted: list[DateRange] = []
    for _ in range(months):
        wanted.append(month_bounds(year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    wanted.reverse()
    return wanted


def month_labels(windows: list[DateRange]) -> list[str]:
    """The ``YYYY-MM`` label of each window, in the order given."""
    return [window.start.strftime("%Y-%m") for window in windows]


def labelled_months(months: int, *, ending: DateRange) -> list[tuple[str, DateRange]]:
    """Each month of a series with its label, oldest first."""
    windows = month_windows(months, ending=ending)
    return list(zip(month_labels(windows), windows, strict=True))
