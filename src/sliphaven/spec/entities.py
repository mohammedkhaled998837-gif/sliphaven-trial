"""Records as the application sees them.

The dataclasses are frozen: a change is a new value, never a mutation in place.
Rows come out of the store as these objects and go back in through the
repositories, so the domain never touches a cursor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sliphaven.clock import SystemClock
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import (
    BerthClass,
    BerthStatus,
    ChargeKind,
    ContractStatus,
    DocumentKind,
    InvoiceStatus,
    RateUnit,
    Season,
    StayStatus,
    VesselType,
    WaitlistStatus,
    WorkOrderStatus,
)


@dataclass(frozen=True, slots=True)
class Marina:
    id: str
    name: str
    currency: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Dock:
    id: str
    marina_id: str
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class Berth:
    id: str
    dock_id: str
    code: str
    berth_class: BerthClass
    length_mm: int
    beam_mm: int
    depth_mm: int
    power_amps: int
    has_water: bool
    status: BerthStatus

    @property
    def is_bookable(self) -> bool:
        return self.status is BerthStatus.IN_SERVICE


@dataclass(frozen=True, slots=True)
class Owner:
    id: str
    name: str
    email: str | None
    phone: str | None
    tax_id: str | None
    billing_address: str | None
    created_at: str
    updated_at: str
    merged_into: str | None = None
    merged_on: date | None = None

    @property
    def merged(self) -> bool:
        """True once this record was folded into another and is kept only for the trail."""
        return self.merged_into is not None


@dataclass(frozen=True, slots=True)
class OwnerNote:
    """One thing the office was told about an owner, and when."""

    id: str
    owner_id: str
    noted_on: date
    author: str
    body: str
    created_at: str
    pinned: bool = False
    due_on: date | None = None
    done_on: date | None = None

    @property
    def has_follow_up(self) -> bool:
        """True when somebody has to come back to this note on a day."""
        return self.due_on is not None

    @property
    def follow_up_open(self) -> bool:
        """True when the follow-up day is still waiting for somebody to do it."""
        return self.due_on is not None and self.done_on is None


@dataclass(frozen=True, slots=True)
class Vessel:
    id: str
    owner_id: str
    name: str
    registration: str
    loa_mm: int
    beam_mm: int
    draft_mm: int
    vessel_type: VesselType
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class BerthHold:
    """A berth kept for somebody who has not signed yet, until the day the hold runs out."""

    id: str
    berth_id: str
    holder: str
    contact: str | None
    period: DateRange
    released_on: date | None
    created_at: str

    @property
    def is_live(self) -> bool:
        return self.released_on is None


@dataclass(frozen=True, slots=True)
class VesselDocument:
    """One certificate on one boat, with the day it stops covering it."""

    id: str
    vessel_id: str
    kind: DocumentKind
    reference: str | None
    expires_on: date
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class RatePlan:
    id: str
    code: str
    berth_class: BerthClass
    season: Season
    unit: RateUnit
    amount: Money
    min_nights: int
    liveaboard_per_night: Money
    water_per_night: Money
    power_included_kwh_milli: int
    effective_from: date
    water_cents_per_m3: int = 0


@dataclass(frozen=True, slots=True)
class WaterReading:
    """Litres through one berth's meter for the interval ending on the day."""

    id: str
    berth_id: str
    contract_id: str | None
    stay_id: str | None
    read_on: date
    litres: int
    created_at: str
    previous_litres: int | None = None
    corrected_on: date | None = None
    correct_reason: str = ""
    rebill_cents: int = 0

    @property
    def corrected(self) -> bool:
        """True once somebody said the number on this row was keyed wrong."""
        return self.corrected_on is not None


@dataclass(frozen=True, slots=True)
class PowerTier:
    plan_id: str
    ordinal: int
    up_to_kwh_milli: int | None
    cents_per_kwh: int


@dataclass(frozen=True, slots=True)
class Contract:
    id: str
    owner_id: str
    vessel_id: str
    berth_id: str
    season: Season
    period: DateRange
    rate_plan_id: str
    status: ContractStatus
    deposit: Money
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class Stay:
    id: str
    owner_id: str
    vessel_id: str
    berth_id: str
    period: DateRange
    rate_plan_id: str
    liveaboard: bool
    status: StayStatus
    checked_out_on: date | None
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class ContractSuspension:
    id: str
    contract_id: str
    period: DateRange
    reason: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Closure:
    id: str
    berth_id: str | None
    dock_id: str | None
    period: DateRange
    reason: str
    created_at: str


@dataclass(frozen=True, slots=True)
class WorkOrder:
    """Dockside work: what is being fixed, who is doing it, and what it cost."""

    id: str
    summary: str
    status: WorkOrderStatus
    opened_on: date
    berth_id: str | None
    dock_id: str | None
    contractor: str | None
    due_on: date | None
    completed_on: date | None
    cost: Money
    closure_id: str | None
    created_at: str
    updated_at: str

    estimate: Money = field(default_factory=Money.zero)
    billed: Money = field(default_factory=Money.zero)
    billed_on: date | None = None
    invoice_id: str | None = None
    bill_reason: str = ""

    @property
    def is_open(self) -> bool:
        return self.status is WorkOrderStatus.OPEN

    @property
    def was_billed(self) -> bool:
        """True once the repair reached an owner's invoice."""
        return self.billed.cents > 0

    @property
    def unbilled(self) -> Money:
        """What the marina paid for the job and never asked anybody to cover."""
        return Money.zero() if self.was_billed else self.cost

    def overdue_on(self, day: date) -> bool:
        """True when the job should have been finished and still is not."""
        return self.is_open and self.due_on is not None and self.due_on < day


@dataclass(frozen=True, slots=True)
class WaitlistEntry:
    id: str
    vessel_id: str
    owner_id: str
    berth_class: BerthClass
    min_length_mm: int
    requested_from: date
    priority: int
    status: WaitlistStatus
    created_at: str
    offered_on: date | None = None

    @property
    def has_open_offer(self) -> bool:
        return self.status is WaitlistStatus.OFFERED and self.offered_on is not None


@dataclass(frozen=True, slots=True)
class MeterReading:
    id: str
    berth_id: str
    contract_id: str | None
    stay_id: str | None
    read_on: date
    kwh_milli: int
    created_at: str
    previous_kwh_milli: int | None = None
    corrected_on: date | None = None
    correct_reason: str = ""
    rebill_cents: int = 0

    @property
    def corrected(self) -> bool:
        """True once somebody said the number on this row was keyed wrong."""
        return self.corrected_on is not None


@dataclass(frozen=True, slots=True)
class Inspection:
    """One walk round the pontoons, by somebody with a clipboard."""

    id: str
    walked_on: date
    walked_by: str
    dock_id: str | None
    note: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Finding:
    """Something wrong on a berth, and what became of it."""

    id: str
    inspection_id: str
    berth_id: str
    severity: str
    summary: str
    raised_on: date
    closed_on: date | None
    work_order_id: str | None
    closed_note: str
    created_at: str
    times_back: int = 0
    reopened_on: date | None = None
    reopen_note: str = ""

    @property
    def open(self) -> bool:
        """True until somebody closes it."""
        return self.closed_on is None

    @property
    def came_back(self) -> bool:
        """True when a fix was claimed and the thing went wrong again."""
        return self.times_back > 0

    @property
    def days_open(self) -> int:
        """How long it has stood, or how long it took to close."""
        end = self.closed_on or SystemClock().today()
        return (end - self.raised_on).days


@dataclass(frozen=True, slots=True)
class WorkStep:
    """One step of a dockside job, and the day it was done."""

    id: str
    work_order_id: str
    ordinal: int
    body: str
    done_on: date | None
    created_at: str

    @property
    def done(self) -> bool:
        return self.done_on is not None


@dataclass(frozen=True, slots=True)
class FindingNote:
    """One thing somebody said about a finding that is still standing."""

    id: str
    finding_id: str
    noted_on: date
    author: str
    body: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Supplier:
    """Somebody the yard buys the shelf from."""

    id: str
    name: str
    contact: str | None
    account_ref: str | None
    created_at: str


@dataclass(frozen=True, slots=True)
class PurchaseOrderLine:
    """One line of an order: what, how many, and what was agreed for it."""

    id: str
    order_id: str
    item_id: str
    quantity_milli: int
    unit_cost: Money
    ordinal: int
    received_milli: int = 0

    @property
    def worth(self) -> Money:
        return Money(self.unit_cost.cents * self.quantity_milli // 1000)

    @property
    def outstanding_milli(self) -> int:
        """What the supplier still owes on this line."""
        return max(self.quantity_milli - self.received_milli, 0)

    @property
    def complete(self) -> bool:
        """True once as much has turned up as was ordered."""
        return self.outstanding_milli == 0


@dataclass(frozen=True, slots=True)
class PurchaseOrder:
    """An order placed with a supplier, and where it has got to."""

    id: str
    supplier_id: str
    ordered_on: date
    status: str
    received_on: date | None
    cancelled_on: date | None
    note: str
    created_at: str
    lines: tuple[PurchaseOrderLine, ...] = ()

    @property
    def open(self) -> bool:
        """True while the yard is still waiting for it."""
        return self.status == "ordered"

    @property
    def worth(self) -> Money:
        return Money.sum(line.worth for line in self.lines)

    @property
    def outstanding_milli(self) -> int:
        """How much of the order the supplier still owes, across every line."""
        return sum(line.outstanding_milli for line in self.lines)

    @property
    def complete(self) -> bool:
        """True when every line has turned up in full."""
        return all(line.complete for line in self.lines)


@dataclass(frozen=True, slots=True)
class FuelTank:
    """A tank on the fuel dock: what is in it, what it cost and what it sells for."""

    id: str
    code: str
    grade: str
    capacity_milli: int
    on_hand_milli: int
    cost_cents_per_litre: int
    price_cents_per_litre: int
    created_at: str
    updated_at: str

    @property
    def litres(self) -> float:
        return self.on_hand_milli / 1000

    @property
    def capacity(self) -> float:
        return self.capacity_milli / 1000

    @property
    def room_milli(self) -> int:
        """How much more the tank will take before it overflows."""
        return max(self.capacity_milli - self.on_hand_milli, 0)

    @property
    def worth(self) -> Money:
        """What is in the tank at what it cost, which is the money sitting in it."""
        return Money(self.cost_cents_per_litre * self.on_hand_milli // 1000)

    @property
    def retail(self) -> Money:
        """What is in the tank at the price it sells for."""
        return Money(self.price_cents_per_litre * self.on_hand_milli // 1000)


@dataclass(frozen=True, slots=True)
class FuelMovement:
    """One change to what is in a tank, and the reason on it."""

    id: str
    tank_id: str
    moved_on: date
    kind: str
    quantity_milli: int
    price_cents_per_litre: int
    cost_cents_per_litre: int
    contract_id: str | None
    berth_id: str | None
    note: str
    created_at: str
    drift_milli: int | None = None

    @property
    def litres(self) -> float:
        return self.quantity_milli / 1000

    @property
    def drift(self) -> float | None:
        """The signed litres a dip found, or None when this is not a dip."""
        return None if self.drift_milli is None else self.drift_milli / 1000

    @property
    def taken(self) -> Money:
        """What the movement was worth at the price on it: a sale's takings, a delivery's cost."""
        return Money(self.price_cents_per_litre * self.quantity_milli // 1000)


@dataclass(frozen=True, slots=True)
class Sublet:
    """A berth lent to a guest for a few nights, with the marina's share of what it earned."""

    id: str
    contract_id: str
    guest: str
    contact: str | None
    period: DateRange
    nightly: Money
    share_bps: int
    cancelled_on: date | None
    created_at: str

    @property
    def nights(self) -> int:
        return self.period.days

    @property
    def worth(self) -> Money:
        """What the guest paid for the nights, at the nightly rate on the record."""
        return Money(self.nightly.cents * self.nights)

    @property
    def share(self) -> Money:
        """The marina's cut of it, in basis points of the worth."""
        return Money(self.worth.cents * self.share_bps // 10_000)

    @property
    def live(self) -> bool:
        """True until somebody cancels it."""
        return self.cancelled_on is None


@dataclass(frozen=True, slots=True)
class StoreItem:
    """A line on the yard's shelf: what it is, how many there are, and when to buy more."""

    id: str
    code: str
    name: str
    unit: str
    on_hand_milli: int
    reorder_milli: int
    unit_cost: Money
    created_at: str
    updated_at: str
    retired_on: date | None = None
    retire_reason: str = ""

    @property
    def retired(self) -> bool:
        """True once the yard stopped stocking the line."""
        return self.retired_on is not None


@dataclass(frozen=True, slots=True)
class StoreMovement:
    """One change to the shelf, and the reason on it."""

    id: str
    item_id: str
    moved_on: date
    kind: str
    quantity_milli: int
    contract_id: str | None
    berth_id: str | None
    unit_cost: Money
    note: str
    created_at: str


@dataclass(frozen=True, slots=True)
class MeterSwap:
    """The day a berth changed meter, with the reading on each side of it."""

    id: str
    berth_id: str
    swapped_on: date
    old_serial: str
    new_serial: str
    closing_kwh_milli: int
    opening_kwh_milli: int
    reason: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Invoice:
    id: str
    number: str
    subject_kind: str
    subject_id: str
    period: DateRange
    status: InvoiceStatus
    issued_on: date | None
    total: Money
    paid: Money
    credited: Money
    created_at: str
    written_off: Money = field(default_factory=Money.zero)
    disputed_on: date | None = None
    dispute_reason: str = ""
    dispute_lifted_on: date | None = None
    dispute_resolution: str = ""

    @property
    def disputed(self) -> bool:
        """True while the office has this invoice under dispute, and not after it is answered."""
        return self.disputed_on is not None and self.dispute_lifted_on is None

    def disputed_as_of(self, day: date) -> bool:
        """Was the query open at the close of that day?"""
        return (
            self.disputed_on is not None
            and self.disputed_on <= day
            and (self.dispute_lifted_on is None or day < self.dispute_lifted_on)
        )

    @property
    def outstanding(self) -> Money:
        """What is still owed: the total less everything that settled it."""
        return self.total - self.paid - self.credited - self.written_off


@dataclass(frozen=True, slots=True)
class Instalment:
    """One day in a payment plan: what is due then, and the order it comes in."""

    id: str
    plan_id: str
    ordinal: int
    due_on: date
    amount: Money


@dataclass(frozen=True, slots=True)
class PaymentPlan:
    """A schedule agreed with an owner for one invoice."""

    id: str
    invoice_id: str
    instalments: int
    every_days: int
    reason: str
    agreed_on: date
    created_at: str
    cancelled_on: date | None = None
    cancel_reason: str = ""

    @property
    def cancelled(self) -> bool:
        """True once the arrangement has been called off."""
        return self.cancelled_on is not None


@dataclass(frozen=True, slots=True)
class Refund:
    """Money the marina handed back against an invoice it had already been paid."""

    id: str
    invoice_id: str
    amount: Money
    method: str
    reason: str
    refunded_on: date
    created_at: str


@dataclass(frozen=True, slots=True)
class CreditNote:
    id: str
    invoice_id: str
    number: str
    amount: Money
    reason: str
    issued_on: date
    created_at: str


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    id: str
    invoice_id: str
    ordinal: int
    kind: ChargeKind
    description: str
    quantity_milli: int
    unit_amount: Money
    amount: Money


@dataclass(frozen=True, slots=True)
class Payment:
    id: str
    invoice_id: str
    amount: Money
    method: str
    received_on: date
    reference: str | None
    created_at: str
    reversed_on: date | None = None
    reverse_reason: str = ""

    @property
    def reversed(self) -> bool:
        """True once the money was taken back, and the invoice owes it again."""
        return self.reversed_on is not None


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    id: str
    group_id: str
    account: str
    debit: Money
    credit: Money
    memo: str
    created_at: str
    posted_on: str | None = None


@dataclass(frozen=True, slots=True)
class AuditEvent:
    id: str
    at: str
    actor: str
    action: str
    entity: str
    entity_id: str
    detail: str


@dataclass(frozen=True, slots=True)
class Reminder:
    """One time the office wrote to an owner about an unpaid invoice."""

    id: str
    invoice_id: str
    sent_on: date
    channel: str
    note: str
    created_at: str
    level: int = 1


@dataclass(frozen=True, slots=True)
class LateFeeRecord:
    """One late fee charged onto an invoice, kept so it is never charged twice."""

    id: str
    invoice_id: str
    charged_on: date
    days_late: int
    rate_bps: int
    amount: Money
    waived: Money = field(default_factory=Money.zero)
    waived_on: date | None = None
    waive_reason: str = ""
