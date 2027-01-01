"""The real entry point, run the way a shell runs it.

Every other CLI test calls the runner in-process. That misses the things only a
real process shows: the module entry point, the exit code a script sees, and the
name the command is logged under. A command that logs itself as the program name
instead of its own is invisible in an operator's log, so one test here reads the
log line back.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SOURCE = ROOT / "src"


def run_cli(*argv: str, db: Path, log_level: str = "WARNING") -> subprocess.CompletedProcess[str]:
    """Run ``python -m sliphaven`` in its own process, with the source on the path."""
    environment = {**os.environ, "PYTHONPATH": str(SOURCE), "SLIPHAVEN_LOG_LEVEL": log_level}
    return subprocess.run(
        [sys.executable, "-m", "sliphaven", "--db", str(db), *argv],
        capture_output=True,
        text=True,
        env=environment,
        cwd=ROOT,
        check=False,
    )


def test_the_module_entry_point_runs_the_same_program(tmp_path: Path) -> None:
    result = run_cli("marina", "setup", "--name", "Harbour Point", db=tmp_path / "marina.db")
    assert result.returncode == 0, result.stderr
    assert "Harbour Point" in result.stdout or "Harbour Point" in result.stderr


def test_a_core_path_works_from_the_command_line(tmp_path: Path) -> None:
    db = tmp_path / "marina.db"
    assert run_cli("marina", "setup", "--name", "Harbour Point", db=db).returncode == 0
    assert run_cli("dock", "add", "--code", "A", "--name", "North", db=db).returncode == 0
    berth = run_cli(
        "berth",
        "add",
        "--dock",
        "A",
        "--code",
        "A1",
        "--class",
        "medium",
        "--length",
        "12",
        "--beam",
        "4.2",
        "--depth",
        "2.5",
        "--power",
        "32",
        db=db,
    )
    assert berth.returncode == 0, berth.stderr
    summary = run_cli("report", "summary", "--month", "2026-05", "--json", db=db)
    assert summary.returncode == 0, summary.stderr
    payload = json.loads(summary.stdout)
    assert payload["berths"] == 1


def test_an_unusable_command_exits_two(tmp_path: Path) -> None:
    result = run_cli("berth", "list", "--dock", "Z9", db=tmp_path / "marina.db")
    assert result.returncode == 2


def test_the_log_names_the_command_that_ran(tmp_path: Path) -> None:
    db = tmp_path / "marina.db"
    assert run_cli("marina", "setup", "--name", "Harbour Point", db=db).returncode == 0
    logged = run_cli("berth", "list", db=db, log_level="INFO")
    assert '"event": "command.done"' in logged.stderr, logged.stderr
    assert '"command": "berth list"' in logged.stderr, logged.stderr


def test_the_installed_script_returns_the_same_exit_code(tmp_path: Path) -> None:
    """The console script is the wrapper setuptools writes around main()."""
    if shutil.which("sliphaven") is None:
        pytest.skip("the console script is not installed on this machine")
    result = subprocess.run(
        ["sliphaven", "--db", str(tmp_path / "marina.db"), "berth", "list", "--dock", "Z9"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2


def ran(*argv: str, db: Path) -> subprocess.CompletedProcess[str]:
    """One command that has to succeed, or the test stops with what it printed."""
    finished = run_cli(*argv, db=db)
    assert finished.returncode == 0, f"{' '.join(argv)}: {finished.stderr[-400:]}"
    return finished


def seeded_marina(db: Path, *, plan: tuple[str, str, str]) -> dict[str, str]:
    """A marina, dock, berth, owner, vessel and one tariff, through the real program.

    ``plan`` is the tariff's code, unit and amount. Every id comes back so a test
    can go straight to the command it is about instead of building the marina
    again in its own words.
    """
    ran("marina", "setup", "--name", "Harbour Point", db=db)
    ran("dock", "add", "--code", "A", "--name", "North", db=db)
    ran(
        "berth",
        "add",
        "--dock",
        "A",
        "--code",
        "A1",
        "--class",
        "medium",
        "--length",
        "12",
        "--beam",
        "4.2",
        "--depth",
        "2.5",
        "--power",
        "32",
        db=db,
    )
    ran("owner", "add", "--name", "A. Fisher", db=db)
    code, unit, amount = plan
    ran(
        "plan",
        "add",
        "--code",
        code,
        "--class",
        "medium",
        "--season",
        "summer",
        "--unit",
        unit,
        "--amount",
        amount,
        "--effective-from",
        "2026-01-01",
        db=db,
    )
    owner = json.loads(run_cli("owner", "list", "--json", db=db).stdout)["owners"][0]["id"]
    ran(
        "vessel",
        "add",
        "--owner",
        owner,
        "--name",
        "Sea Otter",
        "--registration",
        "US-1234",
        "--loa",
        "11.5",
        "--beam",
        "3.6",
        "--draft",
        "1.8",
        "--type",
        "sail",
        db=db,
    )
    vessel = json.loads(run_cli("vessel", "list", "--json", db=db).stdout)["vessels"][0]["id"]
    berth = json.loads(run_cli("berth", "list", "--json", db=db).stdout)["berths"][0]["id"]
    return {"owner": owner, "vessel": vessel, "berth": berth, "plan": code}


def test_the_billing_path_runs_from_the_command_line(tmp_path: Path) -> None:
    """The money path through the real entry point: contract, invoice, arrears."""
    db = tmp_path / "marina.db"
    ids = seeded_marina(db, plan=("MED-SUMMER-MONTH", "month", "1240.00"))
    ran(
        "contract",
        "create",
        "--owner",
        ids["owner"],
        "--vessel",
        ids["vessel"],
        "--berth",
        ids["berth"],
        "--plan",
        ids["plan"],
        "--start",
        "2026-05-01",
        "--end",
        "2026-11-01",
        db=db,
    )
    contract = json.loads(run_cli("contract", "list", "--json", db=db).stdout)["contracts"][0]["id"]
    ran("contract", "activate", contract, db=db)
    billed = ran("invoice", "run", "--month", "2026-05", "--json", db=db)
    assert json.loads(billed.stdout)["invoiced"][0]["total_cents"] == 124_000
    arrears = ran("report", "arrears", "--as-of", "2026-06-30", "--json", db=db)
    assert json.loads(arrears.stdout)["total_cents"] == 124_000


def test_a_transient_stay_is_booked_checked_in_and_invoiced_from_the_command_line(
    tmp_path: Path,
) -> None:
    """The counter path through the real entry point: book, arrive, leave, invoice."""
    db = tmp_path / "marina.db"
    ids = seeded_marina(db, plan=("NIGHT", "night", "75.00"))
    ran(
        "stay",
        "create",
        "--owner",
        ids["owner"],
        "--vessel",
        ids["vessel"],
        "--berth",
        ids["berth"],
        "--plan",
        ids["plan"],
        "--arrival",
        "2026-06-01",
        "--departure",
        "2026-06-04",
        db=db,
    )
    stay = json.loads(run_cli("stay", "list", "--json", db=db).stdout)["stays"][0]["id"]
    ran("stay", "checkin", stay, db=db)
    left = ran("stay", "checkout", stay, "--on", "2026-06-04", "--json", db=db)
    payload = json.loads(left.stdout)
    assert payload["invoice"]["total_cents"] == 22500, payload
    invoices = json.loads(run_cli("invoice", "list", "--json", db=db).stdout)["invoices"]
    assert [(item["number"], item["total_cents"]) for item in invoices] == [
        (f"INV-{invoices[0]['issued_on'][:4]}-0001", 22500)
    ]
