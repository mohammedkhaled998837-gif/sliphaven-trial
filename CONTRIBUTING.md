# Contributing

## Setting up

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## The rules the code follows

- Money is `Money`, never a float. Dimensions are millimetres. Dates are
  half-open `DateRange`s.
- A repository is the only place that writes SQL for its own tables.
- The domain takes records and returns values; it does not print, parse or read
  the environment.
- A command parses, calls the domain and formats. No rules in the CLI.
- Every failure raises a `SliphavenError` subclass with a stable code, so the
  exit status is a property of the error rather than of the caller.
- A comment explains a decision, an invariant or a trade-off. It never restates
  the line below it.

## Before opening a pull request

```bash
ruff check src tests
ruff format --check src tests
mypy
pytest --cov=sliphaven --cov-report=term-missing
python scripts/duplication.py .

The dependency audit is a CI-only gate: `python scripts/audit_runtime.py` runs
`pip-audit` over the runtime lock, which needs the network, so it blocks the
workflow and not the tag. The release gates are the local ones: tests, lint,
format, types, the security rules, coverage and the seeded healthcheck.
```

The duplication gate compares against `docs/duplication-baseline.md`; a change
that raises it needs a reason in the pull request. The gate in CI is a ceiling of
0.25 on the filtered ratio, and it may only be lowered.

## Releasing

Three commands, in this order, on a clean tree:

```bash
python scripts/release.py --gates      # the offline gates, ~80s, records the commit
python scripts/release.py --fresh-env  # install from nothing and run the suite there
python scripts/release.py 0.56.0 --tag # refuses a record that is missing or stale
```

`--gates` writes `.git/sliphaven-gates.json` with the commit it measured, every
gate's result and when it finished; the tag phase refuses a record that belongs
to another commit, is more than half an hour old, is incomplete, or holds a
failure. The tag is cut on `HEAD` and the same command writes
`<repo>.bundle` with `git bundle create --all`.

`--fresh-env` is a phase of its own because it needs the network: it builds a
virtual environment, installs the package with every extra the project declares,
and runs the whole suite there. A record without it is refused, so a tag cannot
be cut on a commit whose install was never tried from nothing. The same run is a
job in the workflow, and `tests/test_gate_consistency.py` holds the two together.

## Commits

One change per commit, in the imperative mood, with a conventional prefix where
it fits: `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`. A commit that
replaces code deletes the old code in the same commit.
## Proving a fix was needed

A bug fix needs evidence that the test fails without it. Run that proof against
the old code, not the working tree: an editable install resolves the package
through a meta-path finder that wins over `PYTHONPATH`, so
`PYTHONPATH=<worktree>/src pytest` in a worktree still imports the installed
source and the proof comes back empty.

Two routes that do work:

- make a virtual environment inside the worktree and install the package into
  it, then run the test there;
- for a defect in the test scaffolding, copy the old `tests/` directory to a
  scratch folder and run it there against the current package, which is the code
  under test for a helper the tests own.

Check that the failing assertion names the file you think it does before
believing the proof. A fix whose proof cannot be reproduced this way is reported
as unproven, not as fixed.
