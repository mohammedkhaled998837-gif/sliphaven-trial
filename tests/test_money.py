"""Money parsing, arithmetic and the exactness guarantees around it."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from tests.cli_runner import invoke_json


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("0", 0),
        ("0.00", 0),
        ("12", 1200),
        ("12.3", 1230),
        ("12.34", 1234),
        ("-0.05", -5),
        ("-1200.00", -120000),
        ("  7.50  ", 750),
    ],
)
def test_parse_accepts_plain_decimal_amounts(text: str, cents: int) -> None:
    assert Money.parse(text).cents == cents


@pytest.mark.parametrize(
    "text",
    ["", " ", "12.345", "1,200.00", "12.", ".50", "1e3", "twelve", "12.3.4", "--1", "+1.00"],
)
def test_parse_refuses_anything_but_two_decimal_places(text: str) -> None:
    with pytest.raises(ValidationError) as caught:
        Money.parse(text)
    assert caught.value.code == "input.invalid"


def test_parse_refuses_non_text() -> None:
    with pytest.raises(ValidationError):
        Money.parse(12.34)  # type: ignore[arg-type]


def test_construction_refuses_float_and_bool() -> None:
    with pytest.raises(ValidationError):
        Money(12.5)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Money(True)  # type: ignore[arg-type]


def test_addition_and_subtraction_are_exact() -> None:
    assert Money.parse("0.10") + Money.parse("0.20") == Money.parse("0.30")
    assert Money.parse("0.30") - Money.parse("0.10") == Money.parse("0.20")
    assert -Money.parse("1.00") == Money.parse("-1.00")
    assert abs(Money.parse("-1.00")) == Money.parse("1.00")


def test_times_requires_a_whole_count() -> None:
    assert Money.parse("12.50").times(3) == Money.parse("37.50")
    with pytest.raises(ValidationError):
        Money.parse("12.50").times(1.5)  # type: ignore[arg-type]


def test_scale_rounds_half_away_from_zero() -> None:
    assert Money(101).scale(Decimal("0.5")) == Money(51)
    assert Money(-101).scale(Decimal("0.5")) == Money(-51)
    assert Money(100).scale(Decimal("0.333")) == Money(33)
    assert Money(200).scale(Decimal("1.005")) == Money(201)


def test_scale_refuses_non_decimal_and_non_finite() -> None:
    with pytest.raises(ValidationError):
        Money(100).scale(0.5)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Money(100).scale(Decimal("NaN"))


# The deadline measures wall clock on a shared machine, which is not a property
# of the arithmetic; a slow example used to fail the build without a bug.
@settings(deadline=None)
@given(
    st.integers(min_value=-10_000_000, max_value=10_000_000),
    st.lists(st.integers(min_value=0, max_value=500), min_size=1, max_size=12),
)
def test_allocate_never_loses_a_cent(total: int, weights: list[int]) -> None:
    if sum(weights) == 0:
        return
    parts = Money(total).allocate(weights)
    assert sum(part.cents for part in parts) == total
    assert all(isinstance(part, Money) for part in parts)


def test_allocate_rejects_bad_weights() -> None:
    with pytest.raises(ValidationError):
        Money(100).allocate([])
    with pytest.raises(ValidationError):
        Money(100).allocate([0, 0])
    with pytest.raises(ValidationError):
        Money(100).allocate([1, -1])


def test_allocate_gives_the_remainder_to_the_largest_share() -> None:
    parts = Money(100).allocate([1, 1, 1])
    assert [part.cents for part in parts] == [34, 33, 33]


def test_sum_of_many_amounts() -> None:
    assert Money.sum([Money(1), Money(2), Money(3)]) == Money(6)
    assert Money.sum([]) == Money(0)


def test_formatting() -> None:
    assert str(Money(123456)) == "1234.56"
    assert str(Money(-5)) == "-0.05"
    assert Money(5).format("USD") == "0.05 USD"
    with pytest.raises(ValidationError):
        Money(5).format("usd")


def test_zero_and_negative_predicates() -> None:
    assert Money(0).is_zero
    assert not Money(1).is_zero
    assert Money(-1).is_negative
    assert not Money(1).is_negative


def test_ordering_supports_sorting_balances() -> None:
    assert sorted([Money(3), Money(-1), Money(2)]) == [Money(-1), Money(2), Money(3)]


def test_revenue_by_month_splits_each_month_by_kind(cli_yard: dict[str, object]) -> None:
    """A season reads as columns: each month's revenue, by what earned it."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05", "2026-06")  # type: ignore[arg-type]
    payload = invoke_json(["report", "revenue", "--month", "2026-06", "--months", "3"], db=db)[1]
    assert payload["total_cents"] == 248000
    months = {row["month"]: row for row in payload["months"]}
    assert set(months) == {"2026-05", "2026-06"}
    for row in months.values():
        assert row["total_cents"] == 124000
        assert row["by_kind_cents"]["berth"] == 124000


def test_revenue_by_month_exports_as_csv(cli_yard: dict[str, object], tmp_path) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    target = tmp_path / "revenue.csv"
    payload = invoke_json(
        [
            "export",
            "revenue",
            "--month",
            "2026-05",
            "--months",
            "1",
            "--out",
            str(target),
        ],
        db=db,
    )[1]
    assert payload["total_cents"] == 124000
    lines = target.read_text().splitlines()
    assert lines[0].startswith("month,")
    assert lines[1].startswith("2026-05,")


def test_the_position_says_what_the_books_say(cli_yard: dict[str, object]) -> None:
    """Cash, receivables, deposits held and revenue, and the books balance."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    invoke_json(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            "300.00",
            "--method",
            "cash",
            "--on",
            "2026-05-10",
        ],
        db=db,
    )
    payload = invoke_json(["report", "position"], db=db)[1]
    assert payload["cash_cents"] == 30000
    assert payload["receivable_cents"] == 94000
    assert payload["revenue_cents"] == 124000
    assert payload["deposits_held_cents"] == 0
    assert payload["reconciles"] is True
    assert sum(payload["balances_cents"].values()) == 0


def test_the_position_can_be_read_as_it_stood_on_a_past_day(cli_yard: dict[str, object]) -> None:
    """A month is closed on figures that later entries are not allowed to change."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    today = invoke_json(["report", "position"], db=db)[1]
    assert today["receivable_cents"] == 124000
    earlier = invoke_json(["report", "position", "--as-of", "2026-01-01"], db=db)[1]
    assert earlier["as_of"] == "2026-01-01"
    assert earlier["receivable_cents"] == 0
    assert earlier["reconciles"] is True


def test_revenue_can_be_read_per_dock(cli_yard: dict[str, object]) -> None:
    """A pontoon that earns least is a tariff decision, not an owner's."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "revenue-docks", "--month", "2026-05"], db=db)[1]
    assert payload["total_cents"] == 124000
    dock = payload["docks"][0]
    assert dock["by_kind_cents"] == {"berth": 124000}
    assert dock["total_cents"] == 124000
    assert payload["docks"] == sorted(payload["docks"], key=lambda row: -row["total_cents"])


def test_the_position_can_be_read_month_by_month(cli_yard: dict[str, object]) -> None:
    """One position says where it stands; the series says whether it is getting better."""
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    payload = invoke_json(["report", "position-trend", "--months", "3"], db=db)[1]
    assert len(payload["months"]) == 3
    months = [row["month"] for row in payload["months"]]
    assert months == sorted(months)
    assert all(row["reconciles"] for row in payload["months"])
    assert payload["months"][-1]["receivable_cents"] == 124000


def test_a_quiet_day_at_the_desk_says_so(cli_yard: dict[str, object]) -> None:
    """Nothing happened is a fact the office wants stated, not left to inference."""
    payload = invoke_json(["report", "desk-day", "--on", "2026-03-01"], db=cli_yard["db"])[1]
    assert payload["quiet"] is True
    assert payload["taken_cents"] == 0
    assert payload["deposits_moved_cents"] == 0
    assert payload["written_off_cents"] == 0
