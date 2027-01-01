"""The columns each table may be written through.

A repository builds its own SQL, so the only thing standing between a typo and a
half-written row is this closed list. It lives in its own module because it is
long and changes only when a migration does, while the helpers that use it
change every day.
"""

from __future__ import annotations

TABLE_COLUMNS: dict[str, frozenset[str]] = {
    "invoice_reminders": frozenset(
        {
            "id",
            "invoice_id",
            "sent_on",
            "channel",
            "note",
            "created_at",
            "level",
        }
    ),
    "marinas": frozenset({"id", "name", "currency", "created_at"}),
    "marina_settings": frozenset({"marina_id", "key", "value"}),
    "docks": frozenset({"id", "marina_id", "code", "name"}),
    "berth_holds": frozenset(
        {
            "id",
            "berth_id",
            "holder",
            "contact",
            "held_from",
            "held_until",
            "released_on",
            "created_at",
        }
    ),
    "inspections": frozenset({"id", "walked_on", "walked_by", "dock_id", "note", "created_at"}),
    "findings": frozenset(
        {
            "id",
            "inspection_id",
            "berth_id",
            "severity",
            "summary",
            "raised_on",
            "closed_on",
            "work_order_id",
            "closed_note",
            "created_at",
            "times_back",
            "reopened_on",
            "reopen_note",
        }
    ),
    "suppliers": frozenset({"id", "name", "contact", "account_ref", "created_at"}),
    "purchase_orders": frozenset(
        {
            "id",
            "supplier_id",
            "ordered_on",
            "status",
            "received_on",
            "cancelled_on",
            "note",
            "created_at",
        }
    ),
    "purchase_order_lines": frozenset(
        {
            "id",
            "order_id",
            "item_id",
            "quantity_milli",
            "unit_cost_cents",
            "ordinal",
            "received_milli",
        }
    ),
    "fuel_tanks": frozenset(
        {
            "id",
            "code",
            "grade",
            "capacity_milli",
            "on_hand_milli",
            "cost_cents_per_litre",
            "price_cents_per_litre",
            "created_at",
            "updated_at",
        }
    ),
    "fuel_movements": frozenset(
        {
            "id",
            "tank_id",
            "moved_on",
            "kind",
            "quantity_milli",
            "price_cents_per_litre",
            "cost_cents_per_litre",
            "contract_id",
            "berth_id",
            "note",
            "created_at",
            "drift_milli",
        }
    ),
    "sublets": frozenset(
        {
            "id",
            "contract_id",
            "guest",
            "contact",
            "start_date",
            "end_date",
            "nightly_cents",
            "share_bps",
            "cancelled_on",
            "created_at",
        }
    ),
    "store_substitutes": frozenset({"item_id", "substitute_id", "note", "created_at"}),
    "store_items": frozenset(
        {
            "id",
            "code",
            "name",
            "unit",
            "on_hand_milli",
            "reorder_milli",
            "unit_cost_cents",
            "retired_on",
            "retire_reason",
            "created_at",
            "updated_at",
        }
    ),
    "store_movements": frozenset(
        {
            "id",
            "item_id",
            "moved_on",
            "kind",
            "quantity_milli",
            "contract_id",
            "berth_id",
            "unit_cost_cents",
            "note",
            "created_at",
        }
    ),
    "meter_swaps": frozenset(
        {
            "id",
            "berth_id",
            "swapped_on",
            "old_serial",
            "new_serial",
            "closing_kwh_milli",
            "opening_kwh_milli",
            "reason",
            "created_at",
        }
    ),
    "berths": frozenset(
        {
            "id",
            "dock_id",
            "code",
            "berth_class",
            "length_mm",
            "beam_mm",
            "depth_mm",
            "power_amps",
            "has_water",
            "status",
        }
    ),
    "owners": frozenset(
        {
            "id",
            "name",
            "email",
            "phone",
            "tax_id",
            "billing_address",
            "created_at",
            "updated_at",
            "merged_into",
            "merged_on",
        }
    ),
    "vessels": frozenset(
        {
            "id",
            "owner_id",
            "name",
            "registration",
            "loa_mm",
            "beam_mm",
            "draft_mm",
            "vessel_type",
            "created_at",
            "updated_at",
        }
    ),
    "rate_plans": frozenset(
        {
            "id",
            "code",
            "berth_class",
            "season",
            "unit",
            "amount_cents",
            "min_nights",
            "liveaboard_cents_per_night",
            "water_cents_per_night",
            "water_cents_per_m3",
            "power_included_kwh_milli",
            "effective_from",
        }
    ),
    "power_tiers": frozenset({"plan_id", "ordinal", "up_to_kwh_milli", "cents_per_kwh"}),
    "contracts": frozenset(
        {
            "id",
            "owner_id",
            "vessel_id",
            "berth_id",
            "season",
            "start_date",
            "end_date",
            "rate_plan_id",
            "status",
            "deposit_cents",
            "bill_until",
            "created_at",
            "updated_at",
        }
    ),
    "contract_suspensions": frozenset(
        {
            "id",
            "contract_id",
            "start_date",
            "end_date",
            "reason",
            "created_at",
        }
    ),
    "stays": frozenset(
        {
            "id",
            "owner_id",
            "vessel_id",
            "berth_id",
            "arrival_date",
            "departure_date",
            "rate_plan_id",
            "liveaboard",
            "status",
            "checked_out_on",
            "created_at",
            "updated_at",
        }
    ),
    "work_orders": frozenset(
        {
            "id",
            "berth_id",
            "dock_id",
            "summary",
            "contractor",
            "status",
            "opened_on",
            "due_on",
            "completed_on",
            "cost_cents",
            "estimate_cents",
            "billed_cents",
            "billed_on",
            "invoice_id",
            "bill_reason",
            "closure_id",
            "created_at",
            "updated_at",
        }
    ),
    "closures": frozenset(
        {
            "id",
            "berth_id",
            "dock_id",
            "start_date",
            "end_date",
            "reason",
            "created_at",
        }
    ),
    "waitlist_entries": frozenset(
        {
            "id",
            "vessel_id",
            "owner_id",
            "berth_class",
            "min_length_mm",
            "requested_from",
            "priority",
            "status",
            "created_at",
        }
    ),
    "meter_readings": frozenset(
        {
            "previous_kwh_milli",
            "corrected_on",
            "correct_reason",
            "rebill_cents",
            "id",
            "berth_id",
            "contract_id",
            "stay_id",
            "read_on",
            "kwh_milli",
            "created_at",
        }
    ),
    "invoices": frozenset(
        {
            "id",
            "number",
            "subject_kind",
            "subject_id",
            "period_start",
            "period_end",
            "status",
            "issued_on",
            "total_cents",
            "paid_cents",
            "credited_cents",
            "written_off_cents",
            "created_at",
            "disputed_on",
            "dispute_reason",
            "dispute_lifted_on",
            "dispute_resolution",
        }
    ),
    "water_readings": frozenset(
        {
            "previous_litres",
            "corrected_on",
            "correct_reason",
            "rebill_cents",
            "id",
            "berth_id",
            "contract_id",
            "stay_id",
            "read_on",
            "litres",
            "created_at",
        }
    ),
    "owner_notes": frozenset(
        {
            "id",
            "owner_id",
            "noted_on",
            "author",
            "body",
            "created_at",
            "pinned",
            "due_on",
            "done_on",
        }
    ),
    "vessel_documents": frozenset(
        {"id", "vessel_id", "kind", "reference", "expires_on", "created_at", "updated_at"}
    ),
    "finding_notes": frozenset({"id", "finding_id", "noted_on", "author", "body", "created_at"}),
    "work_steps": frozenset({"id", "work_order_id", "ordinal", "body", "done_on", "created_at"}),
    "write_offs": frozenset(
        {
            "origin_id",
            "id",
            "invoice_id",
            "amount_cents",
            "reason",
            "written_on",
            "created_at",
            "reversed_on",
            "reverse_reason",
        }
    ),
    "payment_plans": frozenset(
        {
            "id",
            "invoice_id",
            "instalments",
            "every_days",
            "reason",
            "agreed_on",
            "created_at",
            "cancelled_on",
            "cancel_reason",
        }
    ),
    "plan_instalments": frozenset({"id", "plan_id", "ordinal", "due_on", "amount_cents"}),
    "refunds": frozenset(
        {"id", "invoice_id", "amount_cents", "method", "reason", "refunded_on", "created_at"}
    ),
    "credit_notes": frozenset(
        {
            "revenue_kind",
            "charge_reversal",
            "quantity_milli",
            "id",
            "invoice_id",
            "number",
            "amount_cents",
            "reason",
            "issued_on",
            "created_at",
        }
    ),
    "invoice_lines": frozenset(
        {
            "id",
            "invoice_id",
            "ordinal",
            "kind",
            "description",
            "quantity_milli",
            "unit_amount_cents",
            "posted_on",
            "source",
            "amount_cents",
        }
    ),
    "payments": frozenset(
        {
            "id",
            "invoice_id",
            "amount_cents",
            "method",
            "received_on",
            "reference",
            "created_at",
            "reversed_on",
            "reverse_reason",
        }
    ),
    "ledger_entries": frozenset(
        {
            "id",
            "group_id",
            "account",
            "debit_cents",
            "credit_cents",
            "memo",
            "created_at",
        }
    ),
}
