"""Record value objects expose the derived facts the domain leans on."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Berth, Invoice
from sliphaven.spec.enums import BerthClass, BerthStatus, InvoiceStatus


def _berth(status: BerthStatus) -> Berth:
    return Berth(
        id="brt_1",
        dock_id="dck_1",
        code="A1",
        berth_class=BerthClass.MEDIUM,
        length_mm=12000,
        beam_mm=4200,
        depth_mm=2500,
        power_amps=32,
        has_water=True,
        status=status,
    )


def test_only_an_in_service_berth_is_bookable() -> None:
    assert _berth(BerthStatus.IN_SERVICE).is_bookable
    assert not _berth(BerthStatus.OUT_OF_SERVICE).is_bookable


def test_records_are_immutable() -> None:
    berth = _berth(BerthStatus.IN_SERVICE)
    with pytest.raises(FrozenInstanceError):
        berth.code = "B2"  # type: ignore[misc]


def test_invoice_outstanding_is_total_minus_paid() -> None:
    invoice = Invoice(
        id="inv_1",
        number="INV-0001",
        subject_kind="contract",
        subject_id="ctr_1",
        period=DateRange(date(2026, 5, 1), date(2026, 6, 1)),
        status=InvoiceStatus.ISSUED,
        issued_on=date(2026, 5, 1),
        total=Money.parse("1200.00"),
        paid=Money.parse("200.00"),
        credited=Money.zero(),
        created_at="2026-05-01T00:00:00+00:00",
    )
    assert invoice.outstanding == Money.parse("1000.00")
