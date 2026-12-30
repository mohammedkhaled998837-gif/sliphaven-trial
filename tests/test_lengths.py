"""Dimension conversion: metres in, millimetres stored, no float in between."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sliphaven.errors import ValidationError
from sliphaven.lengths import (
    format_metres,
    metres_to_mm,
    mm_to_feet_inches,
    mm_to_metres,
    parse_metres,
)


@pytest.mark.parametrize(
    ("text", "millimetres"),
    [("12", 12000), ("12.5", 12500), ("12.345", 12345), ("0.001", 1), ("7.62m", 7620)],
)
def test_parse_metres_accepts_up_to_a_millimetre(text: str, millimetres: int) -> None:
    assert parse_metres(text) == millimetres


@pytest.mark.parametrize("text", ["12.3456", "abc", "", "-1", "1001"])
def test_parse_metres_refuses_bad_input(text: str) -> None:
    with pytest.raises(ValidationError):
        parse_metres(text)


def test_metres_to_mm_refuses_finer_than_a_millimetre() -> None:
    with pytest.raises(ValidationError):
        metres_to_mm(Decimal("1.0005"))
    with pytest.raises(ValidationError):
        metres_to_mm(Decimal("Infinity"))


def test_round_trip_is_lossless() -> None:
    assert mm_to_metres(12345) == Decimal("12.345")
    assert metres_to_mm(mm_to_metres(9876)) == 9876


def test_mm_to_metres_refuses_non_integers() -> None:
    with pytest.raises(ValidationError):
        mm_to_metres(12.5)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        mm_to_metres(True)  # type: ignore[arg-type]


def test_formatting_trims_trailing_zeros() -> None:
    assert format_metres(12000) == "12"
    assert format_metres(12500) == "12.5"
    assert format_metres(12345) == "12.345"
    assert format_metres(0) == "0"


def test_feet_and_inches_conversion() -> None:
    assert mm_to_feet_inches(3048) == "10'0\""
    assert mm_to_feet_inches(3810) == "12'6\""
    with pytest.raises(ValidationError):
        mm_to_feet_inches(-1)
