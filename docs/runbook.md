# Runbook

## Setting up a marina

1. `sliphaven marina setup --name "..."` creates the record. Do this once; the
   database holds exactly one marina.
2. Add docks, then berths. Record the length, the clear beam between fenders and
   the charted depth; these three numbers decide every fit question later.
3. Add the owners, then their vessels with length overall, beam and draft.
4. Add one rate plan per berth class, season and billing unit. A seasonal
   contract needs a monthly plan; a transient stay needs a nightly one.
5. Set the marina's own rules: `marina set grace_days 1` and
   `marina set late_departure_cents_per_day 5000`.

## The month

1. Enter meter readings as they are taken:
   `sliphaven meter record --berth BERTH --contract CONTRACT --on 2026-05-31 --kwh 150`.
   A reading is the consumption for the interval that ends on that date.
2. Before billing, look at the month:
   `sliphaven invoice run --month 2026-05 --dry-run`. Nothing is written; the
   total is what the run would raise.
3. Bill for real: `sliphaven invoice run --month 2026-05`. Running it again is
   safe: the run reports the invoices it found rather than raising duplicates.
4. Post payments as they arrive:
   `sliphaven payment record --invoice INV-2026-0001 --amount 500.00 --method transfer --on 2026-05-12`.
   When an owner pays several invoices with one transfer, give the amount and let
   the tool spread it: `sliphaven payment allocate --owner OWNER --amount 1300.00 --on 2026-06-15`.
5. Chase the money: `sliphaven report overdue` lists what is past the marina's
   grace period, latest debt first, and `sliphaven report aging --as-of 2026-06-15`
   shows the buckets. At the end of the month,
   `sliphaven report collections --month 2026-05` says what May's billing came to
   and how much of it was collected, credited, written off or is still owed.
6. Write to the late payers, and write it down:
   `sliphaven report reminders` lists the invoices that still owe money and have
   not been written about for a fortnight. After each letter, phone call or visit,
   record it: `sliphaven remind invoice INV-2026-0001 --channel email --on
   2026-06-16 --note "Second chase, promised a transfer"`. The invoice drops off
   the list until the quiet period passes again, and `invoice show` lists every
   reminder recorded against it. A reminder changes nothing about what is owed;
   only a payment, a credit note or a write-off does that.

## At the counter

- A boat arriving: `stay create`, then `stay checkin`. The check-in refuses a
  berth that is taken or too small, and says which.
- A boat leaving: `stay checkout --on DATE`. The stay is priced and invoiced in
  the same transaction, and the departure is recorded even when it is later than
  booked.
- A boat that wants to stay: `stay extend STAY_ID --departure DATE` before it leaves.
  It refuses if the berth is booked for the extra nights, and `--dry-run` quotes
  them first so the office can answer the phone without committing anything.

## Suspending a contract

A boat away cruising keeps its berth but should not be billed for the days it is
not there:

```bash
sliphaven contract suspend CONTRACT_ID --start 2026-07-01 --end 2026-08-01 \
    --reason "Cruising the islands"
sliphaven contract resume CONTRACT_ID
```

The billing run excludes suspended days from the prorated amount.

## Taking a berth out of service

A short closure: `closure add --berth BERTH --start ... --end ... --reason
"Pile inspection"`. A longer one that affects a whole walkway:
`closure add --dock DOCK ...`. Availability treats both as occupied.

## The papers on a boat

Every boat carries insurance and registration, and the office is asked for both
by the harbour master and by its own contract.

```bash
sliphaven vessel document record VSL-1 --kind insurance --expires 2027-03-01 --reference POL-88
sliphaven vessel document list VSL-1
sliphaven report compliance --notice-days 30
```

`report compliance` names the boats with a paper missing, expired, or running out
inside the notice the marina allows itself. `report day` carries the same papers
for the boats that are on the water that morning, and `report stale` keeps a boat
afloat with lapsed insurance on the list of things nobody picked up.

What goes back out is read the same way as what comes in: `report refund-trend` and
`report waiver-trend` repeat the refunds and the waived fees by month.

A plan that has slipped is chased with `remind plan` rather than the dunning ladder, and
`report plan-late` is the list that says who has waited longest.

When an owner asks why a line is on the account, `report account` names the charge typed on and
the fee waived with the words the office used.

An owner who asks whether their account is improving gets `report owner-trend NAME --months 6`,
which is the same arithmetic as the marina's sheet for one row.

Both of those go in the book beside the till as files: `export desk-day --out day.csv` and
`export owner-trend NAME --months 12 --out owner.csv`.

The money side of the same morning is one command: `report desk-day --on yesterday`
says what came in, what went back, what was given up on and what is still held for
owners, so the drawer is closed against a figure rather than a memory.

A marina that will not renew without the papers turns the rule on once:

```bash
sliphaven marina set require_insurance_to_renew 1
```

From then on `contract renew` refuses unless the insurance on file covers the
season being drafted. `contract renew --force "owner sent the policy"` takes the
boat anyway and records the reason, so a decision that went against the rule is
still a decision somebody can read later.

## Backups

```bash
sliphaven db backup /srv/backups/marina-$(date +%F).db
sliphaven db check
sliphaven db verify
```

`db check` reads the SQLite file itself; `db verify` re-proves the business rules
across tables and exits 1 listing any rows that break them. Run both after a
restore.

Keep the copies off the machine. To go back:
`sliphaven db restore /srv/backups/marina-2026-06-01.db --yes`. The restore
checks the copy's integrity first and refuses to run without `--yes`.

## Monitoring

Put the healthcheck in cron every five minutes and let it mail on a non-zero
status:

```bash
*/5 * * * * SLIPHAVEN_DB=/srv/sliphaven/marina.db sliphaven healthcheck || mail -s "sliphaven unhealthy" ops@example.invalid
```

Write the metrics once a minute into the directory node-exporter reads:

```bash
* * * * * SLIPHAVEN_DB=/srv/sliphaven/marina.db sliphaven metrics --out /srv/textfiles/sliphaven.prom
```

`docker-compose.yml` wires both, with node-exporter publishing the file. The
numbers worth alerting on: `sliphaven_occupancy_ratio` falling for a week, and
`sliphaven_invoices_outstanding_cents` climbing while invoices are being issued.

## When something looks wrong

- `sliphaven db check` for file integrity and the schema version.
- `sliphaven db verify` for the rules that span tables: a ledger group that does
  not balance, a berth with two running contracts, an invoice whose total does
  not match its lines.
- `sliphaven report ledger` should always balance; if it does not, stop and keep
  the database for inspection.
- `sliphaven audit show --entity contract --id CONTRACT_ID` shows every change to
  one record, with the actor and the detail.

## A fee on an overdue invoice

`docs/late-fees.md` has the arithmetic, the commands that quote a fee before it is
charged and the ones that charge it. The short version: `report overdue
--late-fee-bps` says what a sweep would take, `invoice late-fee --all-overdue`
takes it, and `report late-fees` shows what was taken.

## A meter reading that will not go in

`docs/readings.md` has the rules: one reading per berth, day and agreement, inside
the agreement's own period, never lower than the one before it. A refusal names
both readings, so a typo is corrected rather than billed.
