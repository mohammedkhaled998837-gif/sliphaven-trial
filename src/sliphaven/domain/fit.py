"""Does a vessel physically fit a berth?

The answer is a list of findings rather than a boolean, because an operator who
is told "no" needs to know whether the boat is too long, too wide, or too deep
at the tide they have. Every check runs; the first failure does not hide the
rest.
"""

from __future__ import annotations

from dataclasses import dataclass

from sliphaven.errors import ValidationError
from sliphaven.spec.entities import Berth, Vessel
from sliphaven.spec.enums import BerthStatus


@dataclass(frozen=True, slots=True)
class FitPolicy:
    """The marina's tolerances, in millimetres."""

    overhang_allowance_mm: int = 500
    fender_clearance_mm: int = 300
    under_keel_clearance_mm: int = 300

    def __post_init__(self) -> None:
        for name in ("overhang_allowance_mm", "fender_clearance_mm", "under_keel_clearance_mm"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValidationError(f"{name} must be a non-negative integer", given=repr(value))


@dataclass(frozen=True, slots=True)
class FitFinding:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class FitResult:
    berth_id: str
    vessel_id: str
    findings: tuple[FitFinding, ...]
    spare_length_mm: int
    spare_beam_mm: int
    spare_depth_mm: int

    @property
    def fits(self) -> bool:
        return not self.findings


def evaluate_fit(
    vessel: Vessel,
    berth: Berth,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
) -> FitResult:
    """Judge ``vessel`` against ``berth`` at a given height of tide."""
    if isinstance(tide_mm, bool) or not isinstance(tide_mm, int):
        raise ValidationError("the tide must be a whole number of millimetres", given=repr(tide_mm))
    findings: list[FitFinding] = []
    if berth.status is not BerthStatus.IN_SERVICE:
        findings.append(FitFinding("berth_out_of_service", f"berth {berth.code} is out of service"))
    spare_length = berth.length_mm + policy.overhang_allowance_mm - vessel.loa_mm
    if spare_length < 0:
        findings.append(
            FitFinding(
                "too_long",
                f"{vessel.name} is {vessel.loa_mm} mm long; berth {berth.code} takes "
                f"{berth.length_mm + policy.overhang_allowance_mm} mm with the overhang allowance",
            )
        )
    spare_beam = berth.beam_mm - policy.fender_clearance_mm - vessel.beam_mm
    if spare_beam < 0:
        findings.append(
            FitFinding(
                "too_wide",
                f"{vessel.name} is {vessel.beam_mm} mm wide; berth {berth.code} leaves "
                f"{berth.beam_mm - policy.fender_clearance_mm} mm between fenders",
            )
        )
    usable_depth = berth.depth_mm + tide_mm - policy.under_keel_clearance_mm
    spare_depth = usable_depth - vessel.draft_mm
    if spare_depth < 0:
        findings.append(
            FitFinding(
                "too_deep",
                f"{vessel.name} draws {vessel.draft_mm} mm; berth {berth.code} has "
                f"{usable_depth} mm usable at this tide",
            )
        )
    return FitResult(
        berth_id=berth.id,
        vessel_id=vessel.id,
        findings=tuple(findings),
        spare_length_mm=spare_length,
        spare_beam_mm=spare_beam,
        spare_depth_mm=spare_depth,
    )
