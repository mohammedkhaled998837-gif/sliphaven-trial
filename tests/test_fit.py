"""The fit rules, and the reasons they give when a boat does not fit."""

from __future__ import annotations

import pytest

from sliphaven.domain.fit import FitPolicy, evaluate_fit
from sliphaven.errors import ValidationError
from sliphaven.spec.enums import BerthStatus
from tests import builders

POLICY = FitPolicy()


def test_a_comfortable_vessel_fits_and_reports_its_margins() -> None:
    result = evaluate_fit(builders.vessel(), builders.berth(), POLICY)
    assert result.fits
    assert result.findings == ()
    assert result.spare_length_mm == 12000 + 500 - 11500
    assert result.spare_beam_mm == 4200 - 300 - 3600
    assert result.spare_depth_mm == 2500 + 0 - 300 - 1800


def test_the_overhang_allowance_lets_a_slightly_longer_boat_in() -> None:
    boat = builders.vessel(loa_mm=12400)
    assert evaluate_fit(boat, builders.berth(), POLICY).fits
    too_long = evaluate_fit(builders.vessel(loa_mm=12600), builders.berth(), POLICY)
    assert not too_long.fits
    assert [finding.code for finding in too_long.findings] == ["too_long"]


def test_beam_is_measured_between_the_fenders() -> None:
    boat = builders.vessel(beam_mm=3950)
    result = evaluate_fit(boat, builders.berth(beam_mm=4200), POLICY)
    assert not result.fits
    assert result.findings[0].code == "too_wide"


def test_draft_is_measured_at_the_tide() -> None:
    boat = builders.vessel(draft_mm=2400)
    berth = builders.berth(depth_mm=2500)
    assert not evaluate_fit(boat, berth, POLICY).fits
    assert evaluate_fit(boat, berth, POLICY, tide_mm=600).fits
    assert evaluate_fit(boat, berth, POLICY, tide_mm=100).findings[0].code == "too_deep"


def test_every_reason_is_reported_not_just_the_first() -> None:
    boat = builders.vessel(loa_mm=20000, beam_mm=6000, draft_mm=4000)
    result = evaluate_fit(boat, builders.berth(), POLICY)
    assert {finding.code for finding in result.findings} == {"too_long", "too_wide", "too_deep"}


def test_an_out_of_service_berth_never_fits() -> None:
    berth = builders.berth(status=BerthStatus.OUT_OF_SERVICE)
    result = evaluate_fit(builders.vessel(), berth, POLICY)
    assert not result.fits
    assert [finding.code for finding in result.findings] == ["berth_out_of_service"]


def test_policy_rejects_negative_tolerances() -> None:
    with pytest.raises(ValidationError):
        FitPolicy(overhang_allowance_mm=-1)


def test_tide_must_be_a_whole_number() -> None:
    with pytest.raises(ValidationError):
        evaluate_fit(builders.vessel(), builders.berth(), POLICY, tide_mm=1.5)  # type: ignore[arg-type]
