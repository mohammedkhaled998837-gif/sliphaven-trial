"""Vessel and berth dimensions in whole millimetres.

Floating point metres are a bad unit for a fit decision: 12.1 m stored as a
float and compared against a 12.1 m berth can come out either way. Every
dimension is an integer number of millimetres, and conversion from the metres a
person types happens once, through Decimal, with any finer precision refused.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sliphaven.errors import ValidationError

_MM_PER_METRE = Decimal(1000)
_MAX_METRES = Decimal(1000)


def parse_metres(text: str) -> int:
    """Parse a metre value such as ``"12.5"`` into millimetres."""
    if not isinstance(text, str):
        raise ValidationError("a dimension must be given as text in metres", given=repr(text))
    raw = text.strip().removesuffix("m").removesuffix("M").strip()
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValidationError("a dimension must be a decimal number of metres", given=text) from exc
    return metres_to_mm(value)


def metres_to_mm(value: Decimal) -> int:
    """Convert metres to millimetres, refusing anything finer than a millimetre."""
    if not isinstance(value, Decimal):
        raise ValidationError("a dimension must be a Decimal number of metres", given=repr(value))
    if value.is_nan() or value.is_infinite():
        raise ValidationError("a dimension must be finite", given=str(value))
    if value < 0:
        raise ValidationError("a dimension cannot be negative", given=str(value))
    if value > _MAX_METRES:
        raise ValidationError("a dimension above 1000 m is not a vessel", given=str(value))
    if value != value.quantize(Decimal("0.001")):
        raise ValidationError(
            "a dimension must be given to the millimetre at most", given=str(value)
        )
    return int((value * _MM_PER_METRE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def mm_to_metres(millimetres: int) -> Decimal:
    if isinstance(millimetres, bool) or not isinstance(millimetres, int):
        raise ValidationError("a dimension must be whole millimetres", given=repr(millimetres))
    return (Decimal(millimetres) / _MM_PER_METRE).quantize(Decimal("0.001"))


def format_metres(millimetres: int) -> str:
    """Render millimetres as metres with the millimetres that matter."""
    value = mm_to_metres(millimetres)
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def mm_to_feet_inches(millimetres: int) -> str:
    """Render millimetres the way a berth list in the US is usually read."""
    if millimetres < 0:
        raise ValidationError("a dimension cannot be negative", given=millimetres)
    total_inches = int(Decimal(millimetres) / Decimal("25.4"))
    feet, inches = divmod(total_inches, 12)
    return f"{feet}'{inches}\""
