"""Closed vocabularies.

Each enum owns its stored spelling, its display spelling, and the parser that
turns operator input into a member. Nothing in the code compares against a bare
string literal: a typo becomes a validation error at the edge instead of a row
the reports silently ignore.
"""

from __future__ import annotations

from enum import Enum
from typing import TypeVar

from sliphaven.errors import ValidationError

_E = TypeVar("_E", bound="LabelledEnum")


class LabelledEnum(str, Enum):
    """A stored string with a human label and a strict parser.

    The label is derived from the stored spelling rather than declared as an
    attribute: an attribute assignment in an enum body becomes a member, which
    would quietly add a bogus ``label`` member to every vocabulary.
    """

    def __str__(self) -> str:
        return str(self.value).replace("_", " ")

    @classmethod
    def parse(cls: type[_E], text: str, *, field: str = "value") -> _E:
        if not isinstance(text, str):
            raise ValidationError(f"{field} must be text", given=repr(text))
        normalised = text.strip().lower().replace("-", "_").replace(" ", "_")
        for member in cls:
            if normalised in (member.value, member.name.lower()):
                return member
        allowed = ", ".join(member.value for member in cls)
        raise ValidationError(f"{field} must be one of: {allowed}", given=text)


class Season(LabelledEnum):
    SUMMER = "summer"
    WINTER = "winter"


class BerthClass(LabelledEnum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"
    SUPERYACHT = "superyacht"


class BerthStatus(LabelledEnum):
    IN_SERVICE = "in_service"
    OUT_OF_SERVICE = "out_of_service"


class VesselType(LabelledEnum):
    SAIL = "sail"
    MOTOR = "motor"
    CATAMARAN = "catamaran"
    WORKBOAT = "workboat"


class ContractStatus(LabelledEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    TERMINATED = "terminated"


class DocumentKind(LabelledEnum):
    """The papers a marina keeps on a boat, each with the day it runs out."""

    INSURANCE = "insurance"
    REGISTRATION = "registration"
    SURVEY = "survey"
    PERMIT = "permit"


class StayStatus(LabelledEnum):
    PLANNED = "planned"
    CHECKED_IN = "checked_in"
    CHECKED_OUT = "checked_out"
    CANCELLED = "cancelled"


class InvoiceStatus(LabelledEnum):
    DRAFT = "draft"
    ISSUED = "issued"
    VOID = "void"


class ChargeKind(LabelledEnum):
    BERTH = "berth"
    POWER = "power"
    WATER = "water"
    LIVEABOARD = "liveaboard"
    LATE_DEPARTURE = "late_departure"
    DISCOUNT = "discount"
    ADJUSTMENT = "adjustment"
    LATE_FEE = "late_fee"


class RateUnit(LabelledEnum):
    NIGHT = "night"
    MONTH = "month"


class WaitlistStatus(LabelledEnum):
    WAITING = "waiting"
    OFFERED = "offered"
    PLACED = "placed"
    WITHDRAWN = "withdrawn"


class WorkOrderStatus(LabelledEnum):
    OPEN = "open"
    DONE = "done"
    CANCELLED = "cancelled"


class Account(LabelledEnum):
    """The chart of accounts Sliphaven keeps a balanced ledger over."""

    RECEIVABLE = "receivable"
    CASH = "cash"
    BERTH_REVENUE = "berth_revenue"
    POWER_REVENUE = "power_revenue"
    WATER_REVENUE = "water_revenue"
    OTHER_REVENUE = "other_revenue"
    CUSTOMER_DEPOSITS = "customer_deposits"
    BAD_DEBT = "bad_debt"
    LATE_FEE_REVENUE = "late_fee_revenue"
