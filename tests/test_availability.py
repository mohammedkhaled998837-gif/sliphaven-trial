"""Availability joins the fit rules to the occupancy windows."""

from __future__ import annotations

from datetime import date

import pytest

from sliphaven.domain.availability import conflicts_with, evaluate_availability
from sliphaven.domain.fit import FitPolicy
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.store.repositories.occupancy import OccupancyWindow
from tests import builders

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


def window(
    *,
    kind: str = "stay",
    ref_id: str = "sty_1",
    berth_id: str | None = "brt_1",
    dock_id: str | None = None,
    period: DateRange | None = None,
    status: str = "planned",
) -> OccupancyWindow:
    return OccupancyWindow(
        kind=kind,
        ref_id=ref_id,
        berth_id=berth_id,
        dock_id=dock_id,
        period=period or DateRange(date(2026, 5, 2), date(2026, 5, 5)),
        status=status,
    )


def test_a_free_berth_is_available() -> None:
    report = evaluate_availability([builders.berth()], [], builders.vessel(), MAY, FitPolicy())
    assert report.is_available
    assert report.available[0].berth.code == "A1"


def test_a_booked_berth_is_not_available() -> None:
    report = evaluate_availability(
        [builders.berth()], [window()], builders.vessel(), MAY, FitPolicy()
    )
    assert not report.is_available
    assert report.options[0].conflicts[0].kind == "stay"


def test_a_berth_that_is_too_small_is_not_available() -> None:
    report = evaluate_availability(
        [builders.berth(length_mm=8000)], [], builders.vessel(), MAY, FitPolicy()
    )
    assert not report.is_available
    assert report.options[0].fit.findings[0].code == "too_long"


def test_a_dock_closure_blocks_every_berth_on_it() -> None:
    berth = builders.berth(dock_id="dck_9")
    closure = window(kind="closure", berth_id=None, dock_id="dck_9", status="closed")
    assert conflicts_with(berth, MAY, [closure])
    other = builders.berth(id="brt_2", code="B1", dock_id="dck_1")
    assert not conflicts_with(other, MAY, [closure])


def test_non_blocking_windows_are_ignored() -> None:
    assert not conflicts_with(builders.berth(), MAY, [window(status="cancelled")])


def test_adjacent_windows_do_not_conflict() -> None:
    handover = window(period=DateRange(date(2026, 4, 28), date(2026, 5, 1)))
    assert not conflicts_with(builders.berth(), MAY, [handover])


def test_ranking_prefers_the_tightest_berth() -> None:
    small = builders.berth(id="brt_s", code="S1", length_mm=12000)
    large = builders.berth(id="brt_l", code="L1", length_mm=24000, beam_mm=7000, depth_mm=4000)
    report = evaluate_availability([large, small], [], builders.vessel(), MAY, FitPolicy())
    assert [option.berth.code for option in report.ranked()] == ["S1", "L1"]


def test_an_empty_window_is_refused() -> None:
    with pytest.raises(ValidationError, match="at least one day"):
        evaluate_availability(
            [builders.berth()],
            [],
            builders.vessel(),
            DateRange(date(2026, 5, 1), date(2026, 5, 1)),
            FitPolicy(),
        )
