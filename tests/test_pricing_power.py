"""Block power tariffs: the ladder, the allowance and the rounding."""

from __future__ import annotations

import pytest

from sliphaven.domain.pricing.power import bill_power
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from tests import builders

LADDER = builders.tiers((100_000, 25), (300_000, 30), (None, 40))


def test_consumption_inside_the_first_block() -> None:
    bill = bill_power(50_000, LADDER)
    assert bill.billable_kwh_milli == 50_000
    assert [slice_.kwh_milli for slice_ in bill.slices] == [50_000]
    assert bill.total == Money(1250)


def test_consumption_across_two_blocks() -> None:
    bill = bill_power(150_000, LADDER)
    assert [(slice_.ordinal, slice_.kwh_milli) for slice_ in bill.slices] == [
        (1, 100_000),
        (2, 50_000),
    ]
    assert bill.total == Money(2500 + 1500)


def test_consumption_past_the_open_block() -> None:
    bill = bill_power(500_000, LADDER)
    assert [(slice_.ordinal, slice_.kwh_milli) for slice_ in bill.slices] == [
        (1, 100_000),
        (2, 200_000),
        (3, 200_000),
    ]
    assert bill.total == Money(2500 + 6000 + 8000)


def test_the_included_allowance_is_taken_off_the_top() -> None:
    bill = bill_power(150_000, LADDER, included_kwh_milli=100_000)
    assert bill.billable_kwh_milli == 50_000
    assert bill.total == Money(1250)


def test_an_allowance_that_covers_everything_bills_nothing() -> None:
    bill = bill_power(40_000, LADDER, included_kwh_milli=40_000)
    assert bill.is_empty
    assert bill.total == Money.zero()


def test_a_tariff_is_required_when_there_is_something_to_bill() -> None:
    with pytest.raises(ValidationError):
        bill_power(10_000, [])


def test_tiers_must_be_contiguous_and_increasing() -> None:
    with pytest.raises(ValidationError):
        bill_power(10_000, builders.tiers((100_000, 25), (50_000, 30)))
    with pytest.raises(ValidationError):
        bill_power(
            10_000,
            [
                builders.tiers((100_000, 25))[0],
                builders.tiers((None, 30))[0].__class__(
                    plan_id="rpl_1", ordinal=3, up_to_kwh_milli=None, cents_per_kwh=30
                ),
            ],
        )


def test_only_the_last_block_may_be_open_ended() -> None:
    with pytest.raises(ValidationError):
        bill_power(10_000, builders.tiers((None, 25), (100_000, 30)))


def test_negative_consumption_is_refused() -> None:
    with pytest.raises(ValidationError):
        bill_power(-1, LADDER)


def test_rounding_is_to_the_nearest_cent() -> None:
    bill = bill_power(333, builders.tiers((None, 25)))
    assert bill.total == Money(8)
