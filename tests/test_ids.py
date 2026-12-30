"""Identifiers sort by creation time and are stable for a pinned instant."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from sliphaven.ids import id_prefix, new_id

MOMENT = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)


def test_ids_carry_their_table_prefix() -> None:
    value = new_id("brt", now=MOMENT, randomness=1)
    assert value.startswith("brt_")
    assert id_prefix(value) == "brt"


def test_ids_sort_in_creation_order() -> None:
    early = new_id("own", now=MOMENT, randomness=7)
    late = new_id("own", now=MOMENT + timedelta(seconds=1), randomness=1)
    assert early < late


def test_same_instant_and_randomness_give_the_same_id() -> None:
    assert new_id("inv", now=MOMENT, randomness=42) == new_id("inv", now=MOMENT, randomness=42)


def test_ids_are_26_characters_of_base32() -> None:
    value = new_id("dck", now=MOMENT, randomness=3)
    body = value.split("_", 1)[1]
    assert len(body) == 26
    assert set(body) <= set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")


def test_bad_prefixes_and_instants_are_refused() -> None:
    with pytest.raises(ValueError):
        new_id("", now=MOMENT)
    with pytest.raises(ValueError):
        new_id("bad prefix", now=MOMENT)
    with pytest.raises(ValueError):
        new_id("brt", now=datetime(2026, 5, 1, 12, 0))
    with pytest.raises(ValueError):
        new_id("brt", now=MOMENT, randomness=1 << 80)
