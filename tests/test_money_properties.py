"""Money and date arithmetic, checked over the whole range rather than at chosen points.

Money and periods are where a wrong answer costs somebody real money or a real day, and both are
arithmetic: a rule that holds for 100 and 250 but not for 99 and 1 is the rule that bills a month
wrong. These are the properties the rest of the code assumes, run over generated values.
"""

from __future__ import annotations

from datetime import date, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from sliphaven.money import Money
from sliphaven.periods import DateRange, days_in_month, month_bounds

CENT = st.integers(min_value=-10_000_000, max_value=10_000_000)


@settings(max_examples=200, deadline=None)
@given(CENT)
def test_a_money_round_trips_through_its_own_cents(cents: int) -> None:
    assert Money(cents).cents == cents
    assert Money.from_cents(cents) == Money(cents)


@settings(max_examples=200, deadline=None)
@given(CENT, CENT)
def test_addition_and_subtraction_undo_each_other(left: int, right: int) -> None:
    assert (Money(left) + Money(right)) - Money(right) == Money(left)


@settings(max_examples=200, deadline=None)
@given(CENT, st.integers(min_value=0, max_value=12))
def test_times_is_repeated_addition(cents: int, count: int) -> None:
    assert Money(cents).times(count) == Money(cents * count)


@settings(max_examples=200, deadline=None)
@given(CENT, st.lists(st.integers(min_value=0, max_value=50), min_size=1, max_size=8))
def test_an_allocation_loses_nothing(cents: int, weights: list[int]) -> None:
    from hypothesis import assume

    assume(sum(weights) > 0)
    parts = Money(cents).allocate(weights)
    assert len(parts) == len(weights)
    assert Money.sum(parts) == Money(cents)


@settings(max_examples=200, deadline=None)
@given(CENT, st.lists(st.integers(min_value=1, max_value=50), min_size=1, max_size=8))
def test_an_allocation_gives_every_weight_its_share(cents: int, weights: list[int]) -> None:
    parts = Money(cents).allocate(weights)
    total = sum(weights)
    for part, weight in zip(parts, weights, strict=True):
        assert abs(part.cents) >= abs(cents) * weight // total


@settings(max_examples=100, deadline=None)
@given(st.lists(CENT, max_size=10))
def test_a_sum_does_not_depend_on_the_order(cents: list[int]) -> None:
    assert Money.sum(Money(value) for value in cents) == Money.sum(
        Money(value) for value in reversed(cents)
    )


DAY = st.dates(min_value=date(2000, 1, 1), max_value=date(2040, 12, 31))


@settings(max_examples=200, deadline=None)
@given(DAY, st.integers(min_value=1, max_value=400))
def test_a_period_holds_the_days_it_says(start: date, length: int) -> None:
    period = DateRange(start, start + timedelta(days=length))
    assert period.days == length
    assert period.contains(start)
    assert not period.contains(start + timedelta(days=length))


@settings(max_examples=200, deadline=None)
@given(DAY, st.integers(min_value=1, max_value=200), st.integers(min_value=1, max_value=200))
def test_overlap_days_agree_between_two_periods(start: date, first: int, second: int) -> None:
    left = DateRange(start, start + timedelta(days=first))
    right = DateRange(
        start + timedelta(days=first // 2), start + timedelta(days=first // 2 + second)
    )
    assert left.overlap_days(right) == right.overlap_days(left)
    assert left.overlaps(right) is (left.overlap_days(right) > 0)


@settings(max_examples=200, deadline=None)
@given(DAY, st.integers(min_value=-400, max_value=400))
def test_shifting_a_period_moves_both_ends(start: date, days: int) -> None:
    period = DateRange(start, start + timedelta(days=30))
    shifted = period.shift(days)
    assert shifted.days == period.days
    assert shifted.start == start + timedelta(days=days)


@settings(max_examples=100, deadline=None)
@given(st.integers(min_value=2000, max_value=2040), st.integers(min_value=1, max_value=12))
def test_a_month_holds_every_day_it_claims(year: int, month: int) -> None:
    period = month_bounds(year, month)
    assert period.days == days_in_month(year, month)
    assert period.start.day == 1
