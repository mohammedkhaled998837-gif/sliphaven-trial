# Sliphaven

Berth allocation, seasonal contracts and metered billing for a small marina.

Sliphaven is a command line operations desk for a marina of a few hundred
berths. It keeps the berth inventory, the vessels that use it, the contracts and
transient stays that occupy it, the closures that take it out of service, the
meter readings that bill against it, and the invoices, payments and ledger that
settle the season.

Money is integer USD cents everywhere. Dimensions are integer millimetres. Dates
are half-open ranges, so a boat leaving on the fourth frees the berth on the
fourth. Nothing in the tool rounds silently: a value that cannot be represented
exactly is refused.

## Install

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
sliphaven --help
```

Requires Python 3.10 or newer.

## Quick start

The fastest way to see what the tool does is the demo seed, which fills an empty
database with a marina of two docks, six berths, three owners and their vessels,
tariffs for both seasons, one seasonal contract and one vessel in the water:

```bash
export SLIPHAVEN_DB=./demo.db
export SLIPHAVEN_ACTOR=harbourmaster
sliphaven demo seed
sliphaven invoice run --month 2026-06
sliphaven report summary --month 2026-06
```

It refuses a database that already holds a marina, so it cannot mix with real
records. To build one by hand instead:

```bash
export SLIPHAVEN_DB=./marina.db
export SLIPHAVEN_ACTOR=harbourmaster

sliphaven marina setup --name "Harbour Point"
sliphaven dock add --code A --name "North walkway"
sliphaven berth add --dock A --code A1 --class medium \
    --length 12 --beam 4.2 --depth 2.5 --power 32

sliphaven owner add --name "A. Fisher" --email fisher@example.invalid
sliphaven vessel add --owner OWNER_ID --name "Sea Otter" --registration US-1234 \
    --loa 11.5 --beam 3.6 --draft 1.8 --type sail

sliphaven plan add --code MED-SUMMER-MONTH --class medium --season summer \
    --unit month --amount 1240.00 --effective-from 2026-01-01 \
    --tier 100:25 --tier open:30

sliphaven contract create --owner OWNER_ID --vessel US-1234 --berth A1 \
    --plan MED-SUMMER-MONTH --start 2026-05-01 --end 2026-11-01
sliphaven contract activate CONTRACT_ID

sliphaven meter record --berth A1 --contract CONTRACT_ID --on 2026-05-31 --kwh 150
sliphaven invoice run --month 2026-05
sliphaven report summary --month 2026-05
```

Every command takes `--json` for machine readable output, either before or
after the command name.

## Read the dial on the last day of each month

Record what the dial shows. The May reading above starts at zero because there
is no earlier figure. The desk says when it makes this assumption. If the
meter already reads 500 on arrival, add `--opening 500` to the first reading.
For example a dial of 650 then bills 150. Water works the same way in litres.

On the same berth, 240 at the end of June after 150 in May means 90 kWh.
At this tariff June costs 1,240.00 plus 22.50. A month without a reading
bills no metered units. The next reading includes the whole difference.

```bash
sliphaven meter record --berth A1 --contract CONTRACT_ID --on 2026-06-30 --kwh 240
sliphaven invoice run --month 2026-06
sliphaven report power --month 2026-06
```

Keep the final dial when a boat leaves. A new boat picks up from that figure.
To separate vacant use, record the empty berth with `meter record --berth A1
--vacant --on DATE --kwh N` or supply the arrival dial with the new boat's
first reading. The difference is shown separately in `report power`. Without
a handover reading there is no way to measure the vacant part.

For a meter change in July, record the final dial and the new opening together.

```bash
sliphaven meter swap A1 --on 2026-07-15 --old-serial M1 --new-serial M2 --closing 412 --opening 0
sliphaven meter record --berth A1 --contract CONTRACT_ID --on 2026-07-31 --kwh 30
```

With June ending at 240, July uses (412 - 240) + (30 - 0) = 202 kWh.

## Correct a reading after billing

Keep the reading ID from `meter record` and the invoice number from `invoice run`.
For the May bill the first 100 kWh cost 25.00 and the next 50 cost 15.00.
The May bill is 1,280.00. If the dial actually showed 180, run these commands on
the day you find the mistake. Substitute the IDs printed by the commands above.

```bash
sliphaven meter list --contract CONTRACT_ID
sliphaven meter correct READING_ID --kwh 180 --reason "Checked the dial photo" --rebill
sliphaven meter history READING_ID
sliphaven invoice show INVOICE_NUMBER
sliphaven report revenue --month 2026-05 --months 1
```

The last 30 kWh cost 9.00. If June was billed at 240, June usage falls from
90 to 60 and the command also credits its invoice 7.50. Both amounts post
today. If you only ran May, only May's invoice is involved. If May was paid,
only 9.00 is due on it. If you do this in July, May still shows 1,280.00. Use `sliphaven report meter-corrections
--month 2026-07` and `sliphaven report revenue --month 2026-07 --months 1`
to check the July movement. Another correction from 180 to 120 gives an 18.00
credit on May and, if June was billed at 240, increases June from 60 to
120 kWh. The office that already took 1,280.00 on May now holds 9.00 too
much on that receipt.

```bash
sliphaven meter correct READING_ID --kwh 120 --reason "Confirmed the final log" --rebill
sliphaven payment list --invoice INVOICE_NUMBER
sliphaven payment receipt --payment PAYMENT_ID
```

If you return the 9.00, record it once with `sliphaven payment refund --invoice
INVOICE_NUMBER --payment PAYMENT_ID --amount 9.00 --reason "Meter credit"`.
The receipt shows the available excess. For water use `sliphaven water correct
READING_ID --litres 600 --reason "Checked the dial photo" --rebill` and
`sliphaven water history READING_ID`. A tariff revision leaves the billed terms
in place. See [the command guide](docs/commands.md#money-dates) for cutoffs and upgrades.

## What it does

- **Fit rules.** A vessel fits a berth when its length is within the berth plus
  the marina's overhang allowance, its beam leaves the fender clearance, and its
  draft clears the charted depth at the tide, less the under-keel clearance.
  Every failing check is reported, not just the first.
- **Availability.** One query gathers every contract, stay and closure that
  overlaps a window; the tool reports which berths are free, which are blocked
  and why, and ranks the free ones tightest first.
- **Contracts.** Seasonal contracts are billed monthly, prorated on the amount
  for the days they cover, with suspension windows excluded. A contract renews
  into the next season as a fresh draft, and either a contract or a stay can move
  to another berth once the new one is proved to fit and be free.
- **Stays.** Transient stays are billed at the counter when the boat leaves,
  with minimum stays, liveaboard surcharges, water, metered power and a late
  departure charge beyond the marina's grace period.
- **Power.** Metered consumption is priced through cumulative tariff blocks
  (for example 100 kWh at 25 cents, then the rest at 30).
- **Invoices and ledger.** Issuing an invoice debits receivables and credits the
  revenue account for each line; a payment debits cash and credits receivables.
  The ledger is append-only and always balances. An invoice that has taken money
  is corrected with a credit note rather than voided, so the original document
  and its history stay intact.
- **Reports.** Occupancy, revenue by kind and month, receivables aging, and a
  trial balance, all exportable as CSV, plus a per-owner statement.
- **Waiting list.** A freed berth is offered to the highest-priority entry that
  fits, with the reason every other entry was passed over.
- **Audit.** Every change records who made it, when, and what changed.
- **Imports.** Owners, vessels, a bank statement and the dock's meter readings
  come in from CSV, with the bad rows named by line number instead of the file
  being refused outright. A reading names only a berth and a day: the importer
  finds the contract or the stay that was on that berth then.

## Running it unattended

The office runs billing from cron and nobody watches the machine, so the tool
answers the two questions that come up then.

**Is it healthy?**

```bash
sliphaven healthcheck
```

Six checks: the database answers, the schema is at the version this build ships,
foreign keys are on, the file accepts a write, the volume has room, and the clock
reads. Status 0 when all pass, 2 when any fails, with the failing check named.
The container's `HEALTHCHECK` runs this command, so `docker ps` shows the state
without any extra wiring.

**What is it doing?**

```bash
sliphaven metrics                    # Prometheus text exposition on stdout
sliphaven metrics --out /srv/textfiles/sliphaven.prom
```

Twelve numbers: berths, occupied berths, occupancy ratio, running contracts,
vessels afloat, the waiting list, invoices issued, money outstanding, ledger
entries, the deposits held and the schema version. Write them to a file and node-exporter's
textfile collector publishes them; `docker-compose.yml` wires exactly that, so
no HTTP server is needed and no port is opened.

**What happened when it broke?**

Set `SLIPHAVEN_SENTRY_DSN` and install the extra:

```bash
pip install -e ".[observability]"
export SLIPHAVEN_SENTRY_DSN=https://key@o0.ingest.sentry.io/0
```

An unexpected exception is then reported with the command line and the actor
attached. With no DSN nothing is sent and nothing is imported; a DSN without the
extra is refused with a message that says which of the two to change.

**With nothing configured**, a crash is still written down: one JSON line per
crash in `~/.local/state/sliphaven/errors.jsonl`, with the time, the command,
the error and the traceback. Point `SLIPHAVEN_ERROR_LOG` somewhere else when the
office keeps its state elsewhere, so a night run that died leaves a file to read
in the morning instead of an empty terminal.

**What did it do while it ran?**

```bash
SLIPHAVEN_LOG_LEVEL=INFO sliphaven report cash --month 2026-06
```

Every command writes one structured line to standard error when it finishes, and
a warning when it refuses: the command, its status and how long it took. Logs go
to standard error so a command that answers in JSON keeps standard output
readable by a script, and the default level keeps both streams quiet.

## Deployment

`docker-compose.yml` has three services: `sliphaven` for administration commands
(`docker compose run --rm sliphaven report summary --month 2026-06`), `metrics`
for the cron run that writes the exposition, and `node-exporter` to publish it.
A `.devcontainer` is included for working on the code itself.

## Exit codes

| status | meaning |
| --- | --- |
| 0 | the command answered |
| 1 | the command answered negatively, or only partially |
| 2 | the input or the environment was unusable |

A refusal such as "that berth is taken" is status 1; a missing record or a
malformed amount is status 2. In `--json` mode a failure prints an object with
`error`, `message` and `details`.

## Documentation

- `docs/architecture.md` the layers and why they are split that way
- `docs/commands.md` every command, its options and its exit status
- `docs/runbook.md` running a marina month by month
- `docs/data-and-egress.md` what is stored, what is logged, what leaves the host
- `SECURITY.md` the trust model of a single-operator tool
- `docs/threat-model.md` the assets, the boundaries and what each input can be abused for
- `CONTRIBUTING.md` how to work on the code

## Licence

MIT. See `LICENSE`.
