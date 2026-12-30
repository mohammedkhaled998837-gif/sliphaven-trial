"""Every closed vocabulary parses strictly and reports what it accepts."""

from __future__ import annotations

import pytest

from sliphaven.errors import ValidationError
from sliphaven.spec.enums import (
    Account,
    BerthClass,
    BerthStatus,
    ChargeKind,
    ContractStatus,
    InvoiceStatus,
    RateUnit,
    Season,
    StayStatus,
    VesselType,
    WaitlistStatus,
)


@pytest.mark.parametrize(
    ("member", "text"),
    [
        (BerthClass.SUPERYACHT, "Superyacht"),
        (BerthClass.SUPERYACHT, " superyacht "),
        (BerthStatus.OUT_OF_SERVICE, "out-of-service"),
        (VesselType.CATAMARAN, "catamaran"),
        (ContractStatus.SUSPENDED, "SUSPENDED"),
        (StayStatus.CHECKED_IN, "checked in"),
        (InvoiceStatus.VOID, "void"),
        (ChargeKind.LATE_DEPARTURE, "late_departure"),
        (RateUnit.MONTH, "month"),
        (WaitlistStatus.OFFERED, "offered"),
        (Season.WINTER, "winter"),
        (Account.BERTH_REVENUE, "berth_revenue"),
    ],
)
def test_parse_accepts_the_stored_spelling_and_the_name(member: object, text: str) -> None:
    assert type(member).parse(text) is member  # type: ignore[attr-defined]


@pytest.mark.parametrize("text", ["", "huge", "out of servic", "1"])
def test_parse_refuses_unknown_values(text: str) -> None:
    with pytest.raises(ValidationError) as caught:
        BerthClass.parse(text, field="class")
    assert "class must be one of" in caught.value.message


def test_parse_refuses_non_text() -> None:
    with pytest.raises(ValidationError):
        BerthClass.parse(3)  # type: ignore[arg-type]


def test_labels_are_human_readable() -> None:
    assert str(BerthClass.LARGE) == "large"
    assert str(ChargeKind.LATE_DEPARTURE) == "late departure"
