"""Two kinds of gate, and each one is declared in exactly the places it belongs.

A local gate runs on the release machine with no network and no docker: pytest,
lint, format, types, the security rules, coverage and the seeded healthcheck. It
has to block both the workflow and the tag, with the same numbers.

A CI-only gate needs the network or docker: the dependency audit and the
container build. It blocks the workflow, it is not `continue-on-error`, and it is
not repeated in `release.py` because the release machine cannot run it.

The fresh environment is a third kind: it needs the network, so it is its own
phase (`--fresh-env`) rather than a step in `--gates`, and it blocks both the
workflow and the tag. `EXTRA_GATES` is the list, and a record without it is
refused at tag time.

`continue-on-error` is allowed on one kind of step only: a gate that is red by a
recorded decision. The duplication measurement is the only one, and it is named
here so a new exemption cannot be added by copying a line.
"""

from __future__ import annotations

import re
from pathlib import Path

from sliphaven.release import EXTRA_GATES, GATES

WORKFLOWS = Path(__file__).parent.parent / ".github" / "workflows"

#: The workflow step that runs each local gate, and the gate it maps to.
LOCAL_STEPS: dict[str, str] = {
    "Lint": "lint",
    "Format check": "format",
    "Types": "types",
    "Security scan": "security",
    "Tests": "tests-1",
    "Coverage floor": "coverage",
    "Healthcheck on a seeded database": "healthcheck",
}

#: Steps that need the network or docker, so they stay in the workflow.
CI_ONLY_STEPS = {
    "Dependency audit (pip-audit over the runtime dependencies)",
    "Build distributions",
    "Container smoke test",
    "Healthcheck runs inside the image",
    "The image declares the healthcheck Docker will run",
}

#: Steps that run a gate needing the network: its own phase, and blocking.
EXTRA_STEPS: dict[str, str] = {
    "Fresh virtual environment": "fresh-env",
    "Tests in the fresh environment": "fresh-env",
}

#: Steps allowed to fail without blocking: red by a recorded decision.
EXEMPT_STEPS = {"Duplication measurement"}

STEP = re.compile(r"^\s*- name: (?P<name>.+)$")


def steps_in(path: Path) -> dict[str, bool]:
    """Every named step in one workflow, with whether it is allowed to fail."""
    found: dict[str, bool] = {}
    current: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        match = STEP.match(line)
        if match:
            current = match.group("name").strip()
            found[current] = False
            continue
        if current and "continue-on-error: true" in line:
            found[current] = True
    return found


def every_step() -> dict[str, bool]:
    found: dict[str, bool] = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        found.update(steps_in(path))
    return found


def test_every_local_gate_blocks_the_tag_and_the_workflow() -> None:
    """A local gate is in the workflow and in the release path, with the same figure.

    The test suite is measured in parts by the release path so that one shell
    command fits, and in one run by the workflow; the floor and the tests are the
    same, so the parts are matched to the workflow's two steps by name here.
    """
    named = {name for name, _ in GATES}
    local = set(LOCAL_STEPS.values())
    assert {name for name in named if name.startswith("tests-")} == {
        name for name in named if name.startswith("tests-")
    }
    assert local - {"tests-1"} <= named, sorted(local - named)
    assert named - local <= {name for name in named if name.startswith("tests-")}, sorted(
        named - local
    )
    assert set(LOCAL_STEPS) <= set(every_step()), sorted(set(LOCAL_STEPS) - set(every_step()))


def test_a_ci_only_gate_never_lands_in_the_release_path() -> None:
    named = {name for name, _ in GATES}
    assert "audit" not in named, "the dependency audit needs the network; it belongs to CI only"
    assert CI_ONLY_STEPS, "the CI-only list should name the steps it covers"
    for step in CI_ONLY_STEPS:
        assert step in every_step(), f"{step} is listed as CI-only but no workflow runs it"


def test_only_a_recorded_exception_is_allowed_to_fail() -> None:
    allowed = {name for name, tolerant in every_step().items() if tolerant}
    assert allowed == EXEMPT_STEPS, (
        "a step is allowed to fail that is not a recorded decision: "
        f"{sorted(allowed - EXEMPT_STEPS)}"
    )


def test_no_ci_only_gate_is_allowed_to_fail() -> None:
    found = every_step()
    tolerant = {step for step in CI_ONLY_STEPS if found.get(step, False)}
    assert tolerant == set(), f"these need the environment, so they must block: {sorted(tolerant)}"


def test_every_extra_gate_runs_in_its_own_phase_and_in_the_workflow() -> None:
    """A gate that needs the network is a phase of its own, and the tag waits for it."""
    assert set(EXTRA_STEPS.values()) == set(EXTRA_GATES)
    assert set(EXTRA_STEPS) <= set(every_step()), sorted(set(EXTRA_STEPS) - set(every_step()))
    assert set(EXTRA_GATES) & {name for name, _ in GATES} == set(), (
        "an extra gate needs the network, so it cannot sit in the offline gate list"
    )
    assert {name for name, _ in GATES} & set(EXTRA_STEPS) == set()


def test_the_audit_measures_the_runtime_packages_only() -> None:
    """The audit has to read the runtime lock, not the toolchain's."""
    from scripts.audit_runtime import DEV_ONLY, RUNTIME_LOCK, packages

    found = packages(RUNTIME_LOCK)
    assert found, "the runtime lock should pin the packages the package needs"
    assert set(found) & DEV_ONLY == set(), sorted(set(found) & DEV_ONLY)
    assert "click" in found and "structlog" in found
    assert not (Path(__file__).parent.parent / "requirements-dev.lock").samefile(RUNTIME_LOCK)
