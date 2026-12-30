"""Settings come from one place, with defaults that a test can predict."""

from __future__ import annotations

from pathlib import Path

import pytest

from sliphaven.config import Settings
from sliphaven.errors import ValidationError


def test_defaults_are_usable_without_any_environment() -> None:
    settings = Settings.from_env({})
    assert settings.db_path == Path.cwd() / "sliphaven.db"
    assert settings.default_actor == "cli"
    assert settings.log_level == "WARNING"
    assert settings.overhang_allowance_mm == 500


def test_environment_overrides_every_supported_setting() -> None:
    settings = Settings.from_env(
        {
            "SLIPHAVEN_DB": "/tmp/berths.db",
            "SLIPHAVEN_ACTOR": "ops",
            "SLIPHAVEN_LOG_LEVEL": "info",
            "SLIPHAVEN_OVERHANG_MM": "750",
            "SLIPHAVEN_FENDER_MM": "100",
            "SLIPHAVEN_UNDER_KEEL_MM": "450",
            "SLIPHAVEN_TIDE_MM": "800",
        }
    )
    assert settings.db_path == Path("/tmp/berths.db")
    assert settings.default_actor == "ops"
    assert settings.log_level == "INFO"
    assert settings.overhang_allowance_mm == 750
    assert settings.fender_clearance_mm == 100
    assert settings.under_keel_clearance_mm == 450
    assert settings.default_tide_mm == 800


def test_bad_values_fail_loudly() -> None:
    with pytest.raises(ValidationError):
        Settings.from_env({"SLIPHAVEN_LOG_LEVEL": "loud"})
    with pytest.raises(ValidationError):
        Settings.from_env({"SLIPHAVEN_TIDE_MM": "high"})
    with pytest.raises(ValidationError):
        Settings.from_env({"SLIPHAVEN_FENDER_MM": "-3"})
    with pytest.raises(ValidationError):
        Settings(db_path=Path("x.db"), default_actor="  ")
