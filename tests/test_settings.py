"""Marina settings: the numbers the billing rules read.

A setting is stored once and read by every rule that needs it, so a value the
rules would refuse has to be refused here, where the person setting it can see
why, rather than at the first charge of the month.
"""

from __future__ import annotations

import sqlite3

import pytest

from sliphaven.clock import FixedClock
from sliphaven.errors import ValidationError
from sliphaven.store.repositories.settings import LATE_FEE_BPS, SettingsRepository


def test_a_rate_over_the_ceiling_is_refused_when_it_is_set(
    connection: sqlite3.Connection, clock: FixedClock, yard: dict[str, object]
) -> None:
    marina = str(yard["marina"].id)  # type: ignore[attr-defined]
    settings = SettingsRepository(connection, clock)
    with pytest.raises(ValidationError, match="cannot exceed 100%"):
        settings.set_int(marina, LATE_FEE_BPS, 10_001, actor="ops")
    assert settings.get_int(marina, LATE_FEE_BPS) == 0
    settings.set_int(marina, LATE_FEE_BPS, 1_200, actor="ops")
    assert settings.get_int(marina, LATE_FEE_BPS) == 1_200


def test_a_negative_setting_is_refused(
    connection: sqlite3.Connection, clock: FixedClock, yard: dict[str, object]
) -> None:
    marina = str(yard["marina"].id)  # type: ignore[attr-defined]
    with pytest.raises(ValidationError, match="cannot be negative"):
        SettingsRepository(connection, clock).set_int(marina, LATE_FEE_BPS, -1, actor="ops")


def test_every_known_setting_has_a_default(
    connection: sqlite3.Connection, clock: FixedClock, yard: dict[str, object]
) -> None:
    marina = str(yard["marina"].id)  # type: ignore[attr-defined]
    effective = SettingsRepository(connection, clock).effective(marina)
    assert LATE_FEE_BPS in effective
    assert effective[LATE_FEE_BPS] == "0"


def test_a_negative_value_is_passed_after_a_double_dash_and_refused(
    cli_yard: dict[str, object],
) -> None:
    """`-1` looks like an option, so the shell needs `--` to pass it as a value.

    The refusal has to be the tool's own: a parsing error would mean the value
    never reached the rule that knows why a negative grace period is wrong.
    """
    from tests.cli_runner import invoke_streams

    db = cli_yard["db"]
    status, _, errors = invoke_streams(["marina", "set", "grace_days", "--", "-1"], db=db)
    assert status == 2
    assert "input.invalid" in errors
    assert "cannot be negative" in errors
