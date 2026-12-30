"""The months a series covers, worked out in one place.

Every trend in the reports walks back from the month it ends on. The walk used to live in each
module; these tests pin the walk itself, including the year boundary and the month the window ends
in, because an off-by-one there moves every trend by a month at once.
"""

from __future__ import annotations

from datetime import date
from itertools import pairwise

import pytest

from sliphaven.domain.reports.series import labelled_months, month_labels, month_windows
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange, month_bounds


def test_a_single_month_series_is_that_month() -> None:
    ending = month_bounds(2026, 5)
    assert month_windows(1, ending=ending) == [DateRange(date(2026, 5, 1), date(2026, 6, 1))]


def test_the_windows_run_oldest_first_and_end_with_the_month_given() -> None:
    windows = month_windows(3, ending=month_bounds(2026, 5))
    assert [window.start.month for window in windows] == [3, 4, 5]
    assert windows[-1] == month_bounds(2026, 5)
    assert windows[0].end == windows[1].start


def test_a_series_that_crosses_the_year_keeps_its_order() -> None:
    windows = month_windows(4, ending=month_bounds(2026, 2))
    assert month_labels(windows) == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_the_labels_carry_the_month_the_window_starts_in() -> None:
    windows = month_windows(2, ending=month_bounds(2026, 12))
    assert month_labels(windows) == ["2026-11", "2026-12"]
    assert [
        (label, window.start.month)
        for label, window in labelled_months(2, ending=month_bounds(2026, 12))
    ] == [
        ("2026-11", 11),
        ("2026-12", 12),
    ]


def test_a_series_of_no_months_is_refused() -> None:
    with pytest.raises(ValidationError):
        month_windows(0, ending=month_bounds(2026, 5))
    with pytest.raises(ValidationError):
        month_windows(-3, ending=month_bounds(2026, 5))


def test_the_windows_are_contiguous_and_cover_the_whole_span() -> None:
    windows = month_windows(12, ending=month_bounds(2026, 12))
    assert windows[0].start == date(2026, 1, 1)
    assert windows[-1].end == date(2027, 1, 1)
    for earlier, later in pairwise(windows):
        assert earlier.end == later.start
