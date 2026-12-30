"""The fresh-environment gate has to install what the project declares.

The gate exists because a machine that has been installing packages for months
holds versions a fresh one does not. It is worth nothing if it installs only the
extras someone remembered to list in the script: the run would pass and a new
user would still hit the missing dependency. These check that the install spec
follows the project file, including an extra added later.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).parent.parent / "scripts/fresh_env_gate.py"


def gate_module():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("fresh_env_gate_under_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["fresh_env_gate_under_test"] = module
    spec.loader.exec_module(module)
    return module


def test_every_declared_extra_is_read_from_the_project() -> None:
    extras = gate_module().declared_extras()
    assert extras == ["observability", "dev"]


def test_the_install_spec_names_each_extra() -> None:
    assert gate_module().install_spec() == ".[observability,dev]"


def test_an_extra_added_later_is_installed_without_touching_the_gate(tmp_path: Path) -> None:
    """A new extra must reach the gate by being declared, not by being remembered."""
    project = tmp_path / "pyproject.toml"
    project.write_text(
        '[project]\nname = "sliphaven"\n\n'
        "[project.optional-dependencies]\n"
        'observability = [\n    "sentry-sdk>=2.0,<4",\n]\n'
        'dev = [\n    "pytest>=8.0",\n]\n'
        'reports = [\n    "reportlab>=4.0,<5",\n]\n'
        "\n[tool.ruff]\nline-length = 100\n"
    )
    module = gate_module()
    assert module.declared_extras(project) == ["observability", "dev", "reports"]
    assert module.install_spec(project) == ".[observability,dev,reports]"


def test_install_and_suite_use_the_new_environment(tmp_path: Path) -> None:
    module = gate_module()
    module.VENV = tmp_path / "venv"
    python = module.VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    with patch.object(module, "run", return_value=0) as run:
        assert module.main() == 0
    assert run.call_count == 4
    assert run.call_args_list[0].args == ([sys.executable, "-m", "venv", str(module.VENV)],)
    for call in run.call_args_list[1:3]:
        assert call.args[0][:4] == [str(python), "-m", "pip", "install"]
    run.assert_called_with([str(python), "-m", "pytest", "-q"], cwd=module.ROOT)
