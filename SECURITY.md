# Security

## Trust model

Sliphaven is a single-operator tool for a marina office. It runs on a machine the
operator controls, against a database file the operator owns. It has no network
interface, no accounts and no passwords, so there is nothing to authenticate.

Every mutation requires an actor, and the actor is written to the audit trail.
That is **attribution, not authentication**: the tool records who said they were
running the command, and cannot prove it. On a shared machine, use the operating
system's own accounts to separate people.

## What the tool protects

- The database file is created 0600 and its directory 0700; both are re-applied
  when the file already exists.
- SQL values are always bound parameters. Optional filters are nullable bound
  parameters and IN lists are one JSON parameter read with `json_each`.
  Identifiers never come from input.
- `LIKE` patterns built from a search term escape `%`, `_` and the escape
  character itself.
- Money is parsed exactly; a value with a fraction of a cent is refused rather
  than rounded.
- Every multi-row write runs in one transaction, and the check-then-write rules
  re-read inside the lock, so two operators cannot both take the same berth.
- The ledger is append-only and every posting is balanced, so a statement can
  always be rebuilt from its entries.

## Dependencies

The audit covers the packages installed with Sliphaven, and only those. They are
listed in `requirements.lock`, which `uv export` produces from the project's own
dependencies with the development extras left out; `scripts/audit_runtime.py`
checks that the lock still holds only those before it runs `pip-audit` over it,
so the audit cannot quietly start measuring the toolchain.

The development toolchain (`pytest`, `ruff`, `mypy`, `hypothesis`, `pip-audit`
and their dependencies) is not installed with the package and never runs on an
operator's machine. A CVE in it is a CVE in a maintainer's tools, not in what
users install. Those findings are out of scope for the audit, and the reason is
here rather than in an ignore flag: an exception a reader cannot see is an
exception nobody reviews.

### Where the tests run

The suite runs in the development environment and again in a fresh virtual
environment built from nothing, with every extra the project declares installed
from the lock. A machine that has been installing packages for months holds
versions a new one does not, and a removed option in a newer client is only visible
in the second run.

That second run needs the network, so it is its own release phase
(`scripts/release.py --fresh-env`) rather than a step in the offline gate list,
and the same run is a job in the workflow. It is recorded like the other gates and
a tag is refused until it has passed for the commit being tagged: the check exists
to catch what the development machine cannot see, which means skipping it once is
the same as not having it.

### Updating the dependencies

The runtime lock is refreshed once a month, and before any release that touches a
dependency:

1. `uv lock --upgrade` refreshes `uv.lock`, then
   `uv export --format requirements-txt --no-hashes --no-emit-project -o requirements.lock`
   writes the runtime lock the audit reads.
2. `python scripts/audit_runtime.py` runs `pip-audit --strict` over that lock and
   has to pass. The same command is the `Dependency audit (pip-audit over the
   runtime dependencies)` step in CI, and it is a CI-only gate: it needs the
   network, which the release machine does not have.
3. `pip-audit -r requirements-dev.lock` is run by hand when the toolchain moves.
   Its findings are the toolchain's, and they are recorded in this file rather
   than in the audit, for the reason above.
4. The changelog entry for that release says which packages moved and to what.

A finding in a runtime package is fixed by moving to a release that has the fix.
If no such release supports the oldest Python version the project supports, the
package is recorded here with its CVE, the reason and the version constraint, and
the audit carries a documented skip next to the line. A red build is never left
standing on the hope that it clears.

## What the tool does not protect

- The database is not encrypted at rest. If the disk is not, use full-disk
  encryption.
- Backups are plain SQLite files with the same protection as the live database.
- There is no role model beyond the recorded actor.

## What the build checks

`ruff check --select S src` runs the security rules on every push, with the
string-built-query rule switched off for the repository modules for the reason
written in `docs/architecture.md`: the queries bind their values and interpolate
only identifiers. `pip-audit` runs over the runtime lock on every push. The duplication
measurement runs on every push as well, prints its numbers in full, and does not
fail the build: its ceilings are deliberately
above what this codebase reaches without breaking its abstractions, and the
number is reported at every release instead.

## Reporting a problem

Open an issue with the version, the command, and the smallest database that
reproduces it. Please do not include real owner data.
