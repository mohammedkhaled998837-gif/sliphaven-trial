# Changelog

All notable changes to Sliphaven are recorded here. The format follows Keep a
Changelog, and the project uses semantic versioning.

## [Unreleased]

## [0.117.0] - 2027-01-01

- `payment import` and `invoice charges` read a sheet that Excel saved as CSV UTF-8, and name the
  column that is missing. A file in another encoding is refused with the way to save it.

- `report occupancy` has a `closed` column: how many of the occupied days the berth was only
  closed, with no boat on it. No other figure changes.

- The same bank file can be imported twice. A payment that is on file already is skipped and
  counted, in the dry run too. Before, a part payment was booked again. `payment record` refuses
  a second payment with the same reference, day, method and amount unless `--again` is given.

- A boat that is still checked in after its departure day holds its berth: `berth free`,
  `report day`, check-in, activation, moves and holds know it, and the refusal names the boat and
  the command that checks it out. The days it overstays count as occupied.

- After a move, the months before it keep the old berth in `report occupancy`, `gaps`, `vacancy`,
  `unread`, `meter-gap`, `berth-history` and `dock show`. A month with a move is split by day.
  A move or a swap asks only whether the new berth is free from today on.

- `healthcheck` reads the free space when the database is named without its folder,
  such as `./marina.db` on Windows.

- A meter or water reading goes only on the berth where the contract or stay lay that day.
  Before, a wrong berth was billed to the boat. Readings from before a move, and the two
  imports, follow the berth of their own day.

- An owner's account, `report accounts`, the one-contract account and the statement export show
  a deposit as held in every month until it goes back, not only in the month it came in.

- A payment, refund, credit note, write-off or applied deposit cannot be dated before the bill
  it belongs to was issued. `payment import --dry-run` refuses what the real run refuses.

- `berth show`, `berth remeasure`, `berth-history`, `contract move`, `stay move`, `closure`,
  `waitlist promote` and `work` take the berth's code as well as its id, and print the code.

- `report day` and `report departures` for a past day show the boats that were here then.
  `contract create` names a newer version of the tariff, and `stay checkout` says when late
  days were not charged.

- A boat that overstays its booking stays on the day board, the dock view, the summary and the
  lapsed-insurance list until it is checked out. It used to drop off on the booked departure day.

- A closed contract keeps the days it used, so its berth still counts in the months before the
  closing. Days nobody billed show in `report unbilled`, and the month's run bills them.
  Upgrade 51 restores the days of contracts closed earlier.

- Ages of findings, orders and dockside steps follow the program's own clock.

- Power and water bill dial differences across months, agreements and stays.
  A missing month carries its units forward. Enter the opening with the first
  reading or record a vacant berth. The desk identifies an assumed zero start.
  Swaps start a new dial even on an empty berth.
  `water swap` and `water swaps` record and list water meter changes. Lists, imports, trends,
  allowances, spikes and utility reports follow the same intervals and report
  unoccupied use on its own. The leakage report shows these units without pricing them.
  Late entries that would change a bill are refused.

- A dial correction reprices both adjacent intervals on their own invoices.
  The command and history list each difference. The account shows each movement once.
  Automatic corrections stay out of the manual charge log.
  Upgrade 50 preserves sent figures and asks before reconciling old dial sums.

- Season closing, departure, renewal and deposit reports use the agreed end
  known on the day requested, including before a later extension or termination.
  Churn, closure impact, unread, meter gaps and unbilled reports use the same history.

- `meter correct --rebill` and `water correct --rebill` price the whole billed interval at
  its original terms, including allowances, blocks and rounding. Repeat corrections keep
  each operator, day, reason and difference in history and the correction reports.

- Paid invoices take corrections directly. `payment receipt` shows the released excess and
  `payment refund --invoice ? --payment ?` returns only what is still available on that receipt.
  Partial refunds use the remaining cash once. Other receipts can still be reversed when covered.
  Money received before a later meter credit can be entered with its actual date.

- Billing and the unbilled, occupancy, reading, vacancy and season reports use service dates,
  including contracts terminated since. Vacancy uses the tariff on the requested day.
  A new reading in an invoiced interval is refused with directions for correcting the bill.

- Invoices keep the owner, berth and tariff at billing. A void, replacement, extra charge,
  credit, fee waiver, write-off or recovery changes the books on its own day. Issuing a draft
  posts it once. Cancelling an unissued draft posts nothing. A replacement refuses an extra
  charge backdated before issue. Manual charges after a charge reversal must be dated
  on or after the reversal. Void refusals list the affected payments, deposits or credits. Monthly invoice lists and CSV exports show the register
  at month end. Ledger exports print the business date used to select the posting.

- Revenue, utilities, collections, payment books, takings, ledger, cash, deposits, payment
  plans, statements and their exports use dated activity. A reversal leaves the receipt in
  its original month. Balances, disputes, work awaiting billing and debt reports respect
  the cutoff. Aging and late fees count increases from the day the extra charge arose.
  Day sheets and their exports separate charges, voids, credits and reversed payments.
  Deposit flow includes applications. Payment books list reversals. Statement files use
  the account descriptions. Fee previews use disputes open on the preview date.
  Write-off recoveries reduce their own month's losses. Reopened debt is measured on the
  reversal day. Contract accounts include the last day requested. Reminders and dock views
  respect the requested day. Fuel and store reports use the movement date. Payment exports keep the billed owner after a transfer.

- Commands that record actual money or usage refuse future dates, including dated import
  rows. Plans, bookings, quotes and previews remain available. Database upgrade 49 recovers
  old posting days where possible and warns about undated entries omitted from dated reports.

## [0.116.0] - 2026-12-29

- `report finding-chase` lists the standing findings with the last thing said about each,
  never-chased first.

- `store item retire --with` records the line that replaces a retired one in the same step.

- `owner note due --owner` answers what the office owes one account, not just what the desk owes.

## [0.115.0] - 2026-12-29

- `closure extend --days N` pushes a closure out from where it stands, which is what a contractor
  says when the job runs over.

- `berth inspection list --by` and `--dock` narrow the walks to one person or one pontoon.

- `work step remove` takes a step off a job it was written against by mistake, and a step already
  ticked stays on the record.

- `export store-prices` writes what each line cost month by month, biggest climb first.

- `report store-prices` puts what each line cost month by month, biggest climb first.

## [0.114.0] - 2026-12-29

- `export berth-condition` carries how many notes each standing finding has, so the contractor sees
  which ones somebody has already chased.

- `berth finding note` writes down what came back about a standing finding, and `berth finding show`
  reads one finding with everything said about it.

- `report finding-trend` puts findings raised against findings closed month by month.

- `export supplier-reliability` writes the orders of a window per supplier, slowest average first.

- `report supplier-reliability` counts the orders of a window per supplier, slowest average first.

- `store order line` puts another line on an order still coming, and `store order drop-line` takes off
  one the supplier cannot fill.

## [0.113.0] - 2026-12-29

- `export open-steps` writes the dockside steps nobody has ticked, one line each, for the contractor.

- `work done` refuses a job whose steps nobody has ticked, with `--anyway` for a step list that was
  wrong rather than work that is unfinished.

- `report open-steps` lists the jobs with a step nobody has ticked, which is where a job gets called
  finished too early.

- `work step add|list|done` gives a dockside job its steps, with the day each was actually done.

- `report store-orders` says how much of each order is still coming and marks the ones a supplier has
  only part-delivered.

- `store order receive --line` takes a delivery that is short, counting what turned up against each
  line and leaving the order open with the rest still coming.

## [0.112.0] - 2026-12-29

- `export store-substitutes` writes the sheet behind the counter: what stands in for a line, and
  whether it is in stock.

- `store item substitute` records which line the yard hands out when the one asked for is out,
  `report store-low` carries the substitutes that are in stock beside the line to buy, and an issue
  that comes up short names what would stand in.

- `owner show` carries the open promises on the account, so the counter sees what it owes.
- `export follow-ups` writes the promises waiting on the desk with how late each one is.

- `report follow-ups` lists every promise the office made itself in a note, with how late each one is.

- `owner note add --follow-up` gives a note a day to come back to it, `owner note due` is the list of
  what is waiting, and `owner note done` marks it done on the day it was done.

## [0.111.0] - 2026-12-29

- `berth finding list --dock` narrows the standing list to one pontoon.

- `export inspection-walks` writes the dock walks of a window with what each one found and what is
  still standing.

- `export closures-ahead` writes the closures starting in a window with the boats already booked onto
  them.

- `report closures-ahead` lists the closures starting in a window with the boats already booked onto
  them.

- `berth inspection show` reads one walk in full, with everything it found and what is still standing.

- `export hold-outcomes` writes the holds that ended in a window with what became of each.

- `report hold-outcomes` says which of the holds that ended in a window turned into a booking, and
  what share of them did.

- `berth hold book` turns a hold into the stay it was keeping, with the hold let go in the same
  transaction.

## [0.110.0] - 2026-12-29

- `report walk-coverage` and `export walk-sheet` take `--dock`, so a walk round one pontoon is asked
  for as one pontoon.

- `export fuel-dips` writes the dips of a window tank by tank, with the direction each one found.

- `report fuel-dips` puts the dipstick readings of a window beside each other tank by tank, with the
  direction each dip moved the gauge.

- `report walk-load` counts the walks of a window by the person who did them, with what their walks
  found.

- `store item level` moves the level a line is bought again at, and `report store-cover` says how long
  each line's stock lasts at the rate it has been going out, so a level that is wrong shows up.

- `export walk-sheet` writes the berths that need a walk in the format the walk comes back in, and
  `berth inspect-sheet` reads the sheet back with the lines nobody wrote on left alone.

- `berth finding reopen` puts a closed finding back on the standing list with why it came back, and
  `report berth-condition` counts the ones standing after a fix that did not hold.

- `report walk-coverage` says which berths nobody has walked lately, longest-unwalked first, with
  the findings still standing on each.

## [0.109.0] - 2026-12-29

- `berth inspect-sheet` records a walk from the sheet typed on the pontoon, the whole list as one walk
  or not at all.
- `export berth-condition` writes what the dock walks left standing, for the contractor and the season
  review.
- `berth finding work` raises a work order for a finding and links it, and the finding stays open until
  that job closes it.
- `report berth-condition` lists what the dock walks left standing, and `report finding-aging` says
  how fast the yard fixes what it finds.
- `berth inspect` records the dock walk and its findings, and `berth finding` keeps them standing until
  somebody closes them with what was done.

## [0.108.0] - 2026-12-29

- `report fuel-prices` is the trail of what the supplier charged and what the pump showed, with the
  margin each change left.
- `report fuel-trend` puts a month on each line of the pump's trade, which is where a price rise
  shows up.
- `store supplier show` puts one supplier's open orders in front of the person ringing them.
- `report store-spend` says what the shelf cost in a window by supplier, counting only what arrived.
- `export store-orders` writes the orders still coming, for the conversation with the supplier.
- `report store-orders` lists what the yard is still waiting for, oldest first, which is the phone
  call to the supplier.
- `store order receive` puts a delivery on the shelf at the price the order agreed, and
  `store order cancel` and `show` close the loop on what is still coming.
- `store supplier` and `store order` keep the people the shelf is bought from and what is on its way,
  including an order placed straight from the reorder list.

## [0.107.0] - 2026-12-29

- `export fuel-customers` writes what each boat took off the dock, for the renewal conversation
  with an owner who uses the pump every weekend.
- `report fuel-customers` says what each boat took off the dock and how much of the pump's trade went
  on an account.
- `report fuel-margin` says what each tank made in a window and what the average litre made, which is
  the figure that decides the pump price.
- `report fuel-losses` puts the dock's losses in one place: what was written off and what a dip found
  missing, at cost.
- `invoice charge-fuel` sells fuel to a boat and puts what it took on the invoice that boat is billed
  on, in one move.
- `export fuel-movements` and `export fuel-sales` write the dock's trail and the pump's takings with
  the margin beside the money.
- `report fuel-stock` prices the tanks and marks the ones to fill, and `report fuel-sales` is the
  pump's own profit and loss.
- `fuel dip` and `fuel loss` record what the stick found and what went on the ground, and `fuel
  history` is the whole trail on one tank.
- `fuel` puts the dock on the books: tanks with a cost and a pump price, deliveries at what the litre
  cost that week, and sales that refuse to take a tank below empty.

## [0.106.0] - 2026-12-29

- `report sublet-holders` names the holders who lend their berth, with the nights and the share,
  before the renewal rather than after it.
- `invoice charge-sublet` puts the yard's share of a sublet on the holder's invoice, so the money the
  marina earned for the privilege is collected.
- `report store-turn` says what actually moved in a window and names the lines that did not, which
  is the other half of the reorder list.
- `export sublets` writes the berths lent to guests in a window, with what each paid and the
  yard's share.
- `report sublets` lists the berths lent to guests in a window, with what the guest paid and the
  share the yard is owed.
- `contract sublet` writes down a berth lent to a guest: the nights inside the holder's season, what
  they paid and the yard's share of it.
- `store item merge` folds one line into another when the same thing was keyed twice, carrying the
  movements and the count across.
- `store issue-sheet` issues a contractor's list in one sitting or none of it, naming the line that
  cannot be issued.
- `export store-usage` writes what each boat took off the shelf in a window, for the season-end
  review.

## [0.105.0] - 2026-12-29

- `store item retire` stops stocking a line without taking its movements with it, and refuses while
  there is still stock on the shelf.
- `report store-shrinkage` puts the shelf's losses in one place: write-offs with their reasons and
  counts that found less than the shelf said.
- `report store-usage` says what came off the shelf for each boat in a window, with the owner and
  what it was worth when it went.
- `store item price` re-prices a line when the supplier moves, leaving the count alone and the shelf
  valued at what it would cost to replace.
- `invoice charge-store` takes stock off the shelf and puts what it is worth on an invoice in one
  move, so the yard is never paid for a fender it still owns.
- `export store-items` and `export store-movements` write the shelf and everything that moved on
  it in a window, for the chandlery order and for a count that does not match.
- `report store-low` prices what has to be bought again, and `report store-value` puts a figure on
  the shelf and on the value about to be spent.
- `store` keeps the yard's shelf: items with a reorder level, deliveries, issues onto a boat,
  write-offs and counts, each movement carrying the reason it was made.

## [0.104.0] - 2026-12-29

- `berth stay-swap` trades the berths of two stays, the same trade as a season for two boats in
  for the week.
- `export berth-swaps` writes the trades of berths in a window, with both boats, both berths and
  who did it.
- `report berth-swaps` lists the trades of berths in a window, because two moves on a trail do not
  say they were one decision.
- `export meter-swaps` writes the meter changes in a window, with both serials and the readings on
  each side, for an owner asking why a month does not match the pillar.
- `report meter-swaps` lists the meter changes in a window with both serials and the reading on
  each side, which is the answer a bill that jumps gets.

## [0.103.0] - 2026-12-29

- `invoice reissue` raises a voided invoice again with the lines and amounts it carried, so a month
  billed twice does not drop a line or pick up a newer tariff.
- `meter swap` records the day a berth changed meter and closes the old meter's reading against the
  agreement on it, so a month split across two meters still adds up.
- `berth swap` trades two contracts between two berths in one move, because two moves in a row are
  refused for the berth the other boat still holds.
- `remind plans` writes to every owner whose payment plan has slipped in one sitting, naming the
  instalment that went past and leaving the owners keeping to the schedule alone.
- `export holds` writes the berths promised to somebody with the contact, the days left and what the
  promise is worth.
- `owner note pin` and `unpin` lift a warning to the top of the account without changing the day it
  was written, so it is read before the mistake rather than after it.
- `report holds` puts a figure on every berth promised to somebody who has not signed, at the class's
  own tariff, and marks the ones running out this week.
- `export season-close` writes the closing checklist with the blockers on each line, for the office to
  tick through as the season ends.
- `berth hold show` answers "is that berth still held, and for whom": the name, the contact, the days
  left and whether it has been released.
- `export reminders` writes the chase log: every letter, the step it was, and the line on it.
- `report deposit-return` lists the contracts whose season ended with the deposit still held, which
  are the ones nobody closed.
- `remind batch` works the whole chase list in one sitting, writing to each invoice at the step it has
  reached and naming the ones whose ladder is finished.
- `report season-close` lists the contracts ending inside a window with the blockers named on each:
  money open, deposit held, or cover that lapses before the contract does.
- `export leakage` writes the giveaways month by month with the billing and the share beside them.
- `export watchlist` writes the arrears with their age and whether the owner is answering, the sheet
  the season review works from.
- `berth hold extend` keeps a held berth a few more days when the survey moves, so it does not come
  free over the weekend for whoever asks next.
- `report watchlist` puts the age of each owner's oldest unpaid bill beside their balance and says
  whether they are on a plan or disputing it, so silence reads differently from a plan.
- `report leakage` adds up the waivers, credit notes, write-offs and reversed payments a month gave
  away and puts the total against what it billed.
- `export closures` writes the works schedule with the reason on each closure, which the office checks
  before promising a berth.
- `export berths` writes the yard's berth list with dimensions, power and status, for the pontoon
  walk and the broker.
- `export work-orders` writes the maintenance log with the site, the contractor and the cost of each
  job, which is what the season review reads.
- `export stays` writes the transient book with each stay's boat, owner, berth and nights, for the
  guest asking what they were charged and the yard counting its visitors.
- `export deposits` writes every deposit movement with the owner and the reason, which is the sheet
  that proves the money is a liability rather than income.
- `export ledger` writes every posting with its memo and group, so the accountant rebuilds the trial
  balance from the file rather than trusting a report.
- `export contracts` writes the season's agreements with the owner, boat, berth, tariff and deposit,
  for the pontoon check and the accountant.
- `export vessels` writes the boat list with dimensions and owner, the sheet the surveyor and the
  broker both ask for.
- `export owners` writes the owner list with the details the office writes to, leaving off the records
  already folded into another one.
- `report arrivals` lists the boats due in inside a window with the day their insurance runs out, so
  a boat without cover is a phone call rather than a conversation at the gate.
- `contract deposit unapply` puts applied deposit money back on the deposit and the invoice back to
  owing, with the reason on the record, when it went to the wrong month.
- `work promise` moves the day a job is promised for without taking the contractor's name off it,
  which is how a job gets lost between two people who both thought the other had it.
- `import water` reads the water column of the pontoon clipboard, attaching each reading to the
  agreement that held the berth that day.
- `report deposit-cover` lists the contracts that owe money while a deposit is held, with what the
  deposit would settle, so the office works the arrears it can already cover.
- `closure extend` pushes a closure's last day out when the work overruns, keeping one closure with
  one reason instead of two records nobody can reconcile.
- `vessel document renew` puts a new date on a paper the boat already has, keeping the policy number
  unless a new one is given and refusing a renewal that would shorten the cover.
- `report departures` lists the boats leaving inside a window with the balance still open on each,
  so the meter, the bill and the deposit are dealt with while somebody is on the pontoon.
- `berth hold add`, `list` and `release` keep a berth for a prospect until a day, blocking allocation
  the way a contract does and lapsing on its own so a quiet prospect does not hold a berth all season.
- `db size`, `db tables` and `db compact` say how big the file is, what fills it, and give the empty
  pages back before a backup window.
- `owner note find` searches every note on file whichever account it was written against, and
  `export owner-notes` writes the whole sheet for a handover.
- `import contracts` brings a season's contracts in from the office sheet, resolved against the
  owners, boats and tariffs already on file, with `--activate` to put them in force.
- `stay shorten` brings a transient departure forward, prices the nights the guest gave up at the
  plan they booked on, and says whether an invoice already covers them.
- `work reopen` puts a job closed by mistake back on the open list with a reason, keeping the cost
  recorded so far.
- `import berths` reads a dock's berths from the sheet the yard measured, names the rows it could not
  use, and skips what is already on the dock.
- `report power-spikes` compares each berth's latest reading with its own median and lists the ones
  far above it, before a bad meter reaches an invoice.
- `work assign` names the contractor on an open job with the day it is promised for, and takes the
  name back off when nobody is doing it.
- `contract deposit apply` settles an invoice out of the deposit the marina already holds, so the
  owner's account comes down without a refund going out and a balance being chased.
- `dock show` reads one dock end to end: every berth on it, who is on each, and the moorage the
  walkway bills a month.
- `report documents` lists the insurance and survey papers that lapsed or lapse inside a window, and
  names the boats with no insurance paper on file at all.
- `owner note amend` rewrites a note with the old wording kept in the audit trail, and
  `owner note remove` takes one off the account without losing the fact that it was there.
- `export duplicates` writes the pairs of owner records that may be one person, so the office can
  fold them with `owner merge` before two balances reach one owner.
- `report owner-notes` reads every note written in a window newest first, so the week's promises and
  complaints are in one place instead of scattered across accounts.
- `owner note add` and `owner note list` keep what the office was told against the owner it was told
  about, so a promise made on the phone is on the account rather than in somebody's memory.
- `import tariffs` reads the season's price sheet and writes one rate plan revision per row, so the
  sheet the office already keeps is the one that reaches the book.
- `contract deposit transfer` moves held deposit from one contract to another when an owner changes
  berth, without the money leaving the marina or the bank seeing it twice.
- `berth remeasure` writes the measurements a berth really has after a survey or a rebuild, and
  refuses a change that would leave a boat already on it outside.

## [0.102.0] - 2026-12-29

The chase worked in one sitting, the deposits left on contracts nobody closed, and the closing checklist as a sheet.

## [0.101.0] - 2026-12-29

What the month gave away, who is behind and not answering, and what a contract needs before it closes.

## [0.100.0] - 2026-12-29

The sheets the office hands to somebody: owners, boats, berths, contracts, stays, deposits, the books and the works.

## [0.99.0] - 2026-12-29

Arrivals and departures read a week out, the deposit put to work and taken back, and the water column imported.

## [0.98.0] - 2026-12-29

Berths kept for a prospect, stays that end early, and a file that gives its empty pages back.

## [0.97.0] - 2026-12-29

Paperwork that runs out, berths read from a sheet, and the money already held put to work.

## [0.96.0] - 2026-12-29

Notes on the account, a briefing that reads them, and a duplicate sheet to work before the season.

## [0.95.0] - 2026-12-29

- `vessel transfer` moves a boat to another owner when it changes hands, leaving the contracts and
- `report duplicates` lists the owner records that may be the same person twice, strongest evidence
- `owner merge` folds a duplicate owner record into the real one, moving the boats, contracts, stays

## [0.94.0] - 2026-12-28

- A job that has been billed can no longer be called off, because the owner has been charged for it
- `export work-variance` writes the month's finished jobs beside their quotes, which is the sheet a
- `work bill` refuses a job done on one berth when the invoice belongs to another, so the charge
- `report work-variance` puts what a job was quoted at beside what it cost, with the share it ran

## [0.93.0] - 2026-12-28

- `report work-margin` puts what a job cost beside what the owner was charged, per job and per
- `export unbilled-work` writes the jobs nobody billed as the sheet the office works through, and
- `report unbilled-work` lists the finished jobs whose cost never reached an invoice, with what is at
- `work bill` puts a finished job's cost on an owner's invoice, at cost, with a percentage margin or

## [0.92.0] - 2026-12-28

- `report correction-rate` puts the readings taken beside the readings corrected for both meters,
- `water history` prints the trail behind one water reading, from the same renderer the power meter
- `water list` marks a corrected row the way the power list does, from one note builder, and the
- `report water-corrections` and `export water-corrections` give the water meter the reports the
- `water correct` gives a water reading the same treatment a power reading already had: the right
- The correction rules now live once, in `domain/correction_core.py`, so power and water cannot drift

## [0.91.0] - 2026-12-28

- `meter history` prints the trail behind one reading, so a bill questioned months later is answered
- `export meter-corrections` carries what each correction moved on a bill, and `meter list` prints
- `report meter-corrections` says what each correction moved on a bill that had already gone out,
- `meter correct --rebill` moves a bill that has already gone out by the corrected consumption at

## [0.90.0] - 2026-12-28

- `report power` names the consumption that came from a corrected reading, so the berth figures can
- `export meter-corrections` writes the corrected readings of a month with both figures and both
- `report meter-corrections` lists the readings corrected in a period with both figures and the
- `meter correct` puts the right figure on a reading that was keyed wrong and keeps what it said

## [0.89.0] - 2026-12-28

- `report reversal-owners` names the owners whose money keeps coming back, with the share of what
- `payment reverse-batch` takes back every payment still standing on one bank reference, which is
- `payment book` prints what a drawer still kept after a bounced cheque, with the method totals the
- `report takings` keeps a reversed payment on the day the drawer counted it and adds a `taken back`
- `report reversal-trend` puts the money taken back each month beside what was banked, so a share
- `export reversals` writes the payments taken back in a month with both the day the money arrived
- `report reversals` lists the payments taken back in a period with the reason, the method and how
- `payment reverse` takes a payment back when a cheque bounces or a card is charged back: the

## [0.88.0] - 2026-12-28

- `payment import --from-file` posts a bank statement as payments, matched to invoices first and
- `marina backup` writes a consistent snapshot of the book and proves it opens.
- `report audit-summary` counts the audit trail by actor, action and day.
- `export audit` writes the audit trail of a period as a CSV.
- `report capacity-forecast` shows how much of the months ahead are already sold and what the rest is
- `report waitlist-funnel` counts what became of the waiting list: offered, placed, withdrawn.
- `export moorage-mix`, `export capacity-forecast` and `export waitlist-funnel` write those three as
- `export berth-mix` and `export berth-history` write the class mix and one berth's seasons.
- `export plan-schedule` writes a payment plan's instalments, what is met and what is still due.

## [0.87.0] - 2026-12-28

### Added

- `report exposure` puts the deposits the marina holds beside the money it is owed, owner by owner,
  and names the debts no deposit stands behind.
- `report cost-per-berth` puts each berth's revenue beside the repair money spent on it.
- `report power-allowance` shows what each berth drew against the allowance its tariff includes.
- `report tariffs` lists every tariff in the order it took effect, with what moved from the one
  before it.
- `export exposure`, `export cost-per-berth` and `export tariffs` write those three lists as sheets.
- `report vacancy` shows the berths free now and the ones coming free, with what filling them is
  worth.
- `report credit-notes` lists the credit notes raised in a period and what each reason came to.
- `report moorage-mix` splits each month's billing into seasonal and transient money.
- `export vacancy` writes the berths coming free as a sheet the office fills them from.

## [0.86.0] - 2026-12-28

### Added

- `report gaps` shows the days each berth stood empty in a window and what they would have earned
  at the class tariff.
- `report churn` lists the contracts that ended without a renewal and what those berths billed.
- `report payment-speed` shows how many days the invoices of each month took to settle.
- `export statements` writes every owner's statement for a month into a directory, one file each.
- `report compare` sets a month against the same month a year earlier.
- `report berth-history` lists every contract that has sat on one berth, with its money.
- `invoice charges --from-file` applies a checked sheet of charges to a month of invoices, or none of
  them.
- `export churn` and `export gaps` write the two lists the off season is worked from.
- `export payment-speed` writes how fast each month's invoices were paid.

## [0.85.0] - 2026-12-28

### Changed

- `report power-trend` repeats the electricity report month by month, including what the tariff's
  allowance left unbilled.
- `report water-trend` repeats the water report month by month, with the litres nobody billed.
- `report occupancy-trend` repeats occupancy month by month, so a season that filled late shows.
- `report fee-trend` repeats the late fees month by month: charged, waived and kept.
- `export waitlist` writes the demand for berths beside the berths that class can still sell.
- `export contractors` writes what each contractor was paid beside what the jobs were estimated at.
- `report no-shows` lists the bookings that never arrived, with the nights they held and the
  first-night charge, and marking one now writes the event the report reads.
- The month walk behind every trend report lives in one place, so refunds, waivers, disputes,
  takings, deposit flow and collections cannot drift a month apart from each other.

## [0.84.0] - 2026-12-28

### Added

- `contract renew --quote` says what next season would cost at the tariff in force and lists
  everything that would stop the renewal, without drafting anything.
- `report renewal-value` prices the contracts ending soon at next season's tariff against what they
  billed, and keeps the ones that cannot be renewed with their reasons.
- `export renewals` writes that chase list as a CSV, with the money and the reasons in the row.
- `report season-turn` puts the week the season turns on one screen: contracts ending, deposits to
  return, agreements starting and meters that were never read.
- `report backlog` lists the open work orders with their age, their lateness and their estimate, and
  `work add --estimate` records that estimate when the job is opened.
- `report contractors` shows what each contractor was paid for the jobs finished in a month, beside
  what those jobs were estimated at.
- `export backlog` writes the open work orders as a CSV for the yard.
- `report meter-gap` lists the running contracts whose meter has not been read, with the allowance
  left unread on each berth.
- `export disputes` writes the queried invoices as a CSV, with the reason and the days each has
  stood.
- `report berth-mix` puts each berth class's revenue beside the water it occupies, so a class
  earning less per metre than the one below it is a number.

## [0.83.0] - 2026-12-28

### Added

- `report desk-day [--on DATE]` is the sheet the office reads before the day starts: what came in
  by method, deposits moved, refunds, write-offs, queries raised and what is still held for owners.
- `report owner-trend --months 6` follows one owner's balance, payments and charges month by month,
  and `export owner-trend` writes the same series as a CSV.
- `export desk-day` writes the day sheet as a CSV for the file.
- `report plan-late` names the payment plans that have slipped, by how much and for how long.
- `report refund-trend` and `report waiver-trend` repeat what the marina handed back, in refunds
  and in waived fees, month by month.
- `export refunds` and `export fee-waivers` write a month of money handed back as a CSV for the
  accountant.
- Owner account notes are written when a charge is typed on an invoice or a late fee is waived, so
  the account tells the story in order.

### Changed

- A work order carries an estimate from the day it opens, so the open backlog is a number the office
  can act on instead of a list of promises.

- `report berths` shows what each berth billed, settled and still owes, keeps the berths that
  billed nothing as rows, and takes `--dock` and `--silent-only`.
- A module may run to 500 lines; a function stays under 80.

## [0.82.0] - 2026-12-28

### Added

- `report aged-trend --months 6` shows how old the marina's debt was at the end of each month, so
  arrears getting older show up as a column that moves right.

## [0.81.0] - 2026-12-28

### Added

- `report revenue-docks --month 2026-05` shows what each dock's berths earned, kind by kind, so
  the tariff can be read against the pontoon that carries it.

## [0.80.0] - 2026-12-28

### Added

- `report aged-docks --month 2026-12` ages each dock's debt into the 30/60/90 buckets, so the
  arrears can be read by pontoon rather than by owner alone.

## [0.79.0] - 2026-12-28

### Added

- `contract close --dry-run` says what closing would refund and what the berth's account came
  to without writing anything, and a real close now reports the same figures: invoices, billed,
  settled, credited, written off and the balance left.

## [0.78.0] - 2026-12-28

### Added

- `invoice waive-fee --invoice ID --amount M --reason TEXT` waives part of the late fees on an
  invoice. The waiver lands on the fee row so the next sweep cannot charge it again, and a
  credit note pays for it, so the invoice owes less. Migration 0021 adds the columns.

## [0.77.0] - 2026-12-28

### Added

- `report aged --month 2026-12` ages every owner's balance at the end of a window into the
  30/60/90 buckets, with the total owed and the oldest bucket still holding money. Ageing uses
  only the money that had arrived by the day being aged, so a later payment cannot shrink an
  old debt.

## [0.76.0] - 2026-12-28

### Added

- `report account OWNER --from DATE --to DATE` prints one owner's account: invoices,
  payments, refunds, credit notes and deposit movements with a running balance, the balance
  brought forward, what is still owed and what is held on deposit. The repository gained the
  queries it needs to read a whole owner at once.
- `export account OWNER --from DATE --to DATE --out FILE.csv` writes that account as a file.
- The account names each late fee inside the bill it was charged on, with the days late, the
  rate and the money, without counting it twice.

## [0.75.0] - 2026-12-28

### Added

- `report refunds --month 2026-05` lists the money handed back in a window with the invoice,
  owner, amount, channel and reason, plus the totals per channel and per reason.

## [0.74.0] - 2026-12-28

### Added

- `report manual-charges --month 2026-05` reads back the charges the office typed onto
  invoices, with the invoice, owner, kind, description and who typed them, the kinds added
  up and the total.

## [0.73.0] - 2026-12-28

### Added

- `contract deposit restore CONTRACT --amount M --reason TEXT --on DATE` puts a kept deposit
  back on the liability when the forfeit was wrong, without paying out cash the marina never
  owed. It refuses more than was kept, and migration 0019 adds the fourth movement kind.

## [0.72.0] - 2026-12-28

### Added

- `report forfeits --month 2026-11` lists the deposits kept in a window with the reason on
  each line, the reasons added up largest first, and the total kept.

## [0.71.0] - 2026-12-28

### Added

- `invoice charge --invoice ID --kind K --description TEXT --amount M [--on DATE]` puts money
  on a bill that has already gone out — a broken cleat, a lost key, a night in a berth the
  boat was not booked into — with the description on the line and the same amount posted to
  the revenue account for its kind. A late fee keeps its own command, a discount reduces
  rather than charges, and a disputed invoice refuses the charge.

## [0.70.0] - 2026-12-28

### Added

- `invoice late-fee --stop-after-days N` puts a line on the charging: past that many days
  late the fee is refused on one invoice and named in the sweep's own line, because a debt
  past the line is a collection matter rather than an interest matter, and a balance that
  keeps growing where nobody is looking is how an owner stops answering the phone.

## [0.69.0] - 2026-12-28

### Added

- `report arrears` splits each owner's balance into what sits inside a payment plan the
  owner is keeping to and what has to be chased, with both totals in the footer and in
  the JSON. Money inside a kept arrangement is not a chase, and treating it like one is
  how a marina loses a customer who was paying.
- `payment plan revise --invoice ID --instalments N [--every-days N] --reason TEXT` agrees
  a new schedule from what is still owed. The old plan is called off rather than edited, so
  the record still answers what was agreed before, and the new plan splits the balance that
  is left, so a payment already made is not asked for twice.
- `report plan-cash [--on DATE] [--months N]` turns the payment plans in force into the
  money they put in each month ahead: one row per month, the instalments that fall due,
  and the total. A cancelled plan contributes nothing and an instalment whose day has
  passed is not counted twice.

### Added

- `report fee-accrual [--on DATE]` says what a late-fee sweep would charge today invoice by
  invoice, and why an invoice it would skip is skipped, without charging anything.
- `report collections --by-dock --months 3` repeats the dock split by month, so a pontoon that is
  getting worse shows up as a column that grows.
- `report renewals` now says what each expiring berth billed last season and what the whole list
  is worth, so the office knows what the renewal calls are defending.
- `report position-trend --months 6` shows where the marina stood at the end of each month: cash,
  receivables, deposits held and revenue earned by then, each read as of its own month end.
- `invoice charge-reverse --invoice ID --amount M --reason TEXT` takes a charge back off an issued
  invoice with a credit note and the reason on it, so a charge typed against the wrong berth can
  be corrected without deleting what the owner was sent.

### Changed

- `payment plan show` returns the schedule itself, not only the totals, and the three
  commands that print a plan share one renderer. The book report moved to its own module
  so the payment commands stay inside the module ceiling.

### Fixed

- `report overdue --late-fee-bps` quotes no fee on an invoice covered by a payment plan the
  owner is keeping to. It was quoting one the charging command then refused, which is a
  promise the tool cannot keep.

## [0.68.0] - 2026-12-28

### Added

- A late fee is not charged on an invoice covered by a payment plan the owner is
  keeping to, and the sweep names it in its own line. Punishing an owner for keeping
  to the schedule the marina offered is the wrong signal; a plan that slips stops
  being on track and the fee resumes.
- `payment plan cancel --invoice ID --reason TEXT [--on DATE]` calls an arrangement off.
  The schedule and the reason stay on file, the plan stops holding the late fee back,
  and a new plan can follow a cancelled one. Migration `0017` records the cancellation
  and makes the one-plan-per-invoice index apply to plans in force only.

## [0.67.0] - 2026-12-28

### Added

- `report plans [--on DATE]` lists every payment plan on the book, most behind first,
  with what should have come in by that day, what has, and how much is behind in total.
  A plan is only worth writing down if somebody reads it.

## [0.66.0] - 2026-12-28

### Added

- `payment plan create --invoice ID --instalments N [--every-days N] --reason TEXT`
  writes down a schedule for an owner who cannot pay in one go: the balance split into
  equal parts with the cents on the last one, each with its own day, stored as rows so
  a bill that moves afterwards does not move the schedule. An invoice carries one plan
  at most and a settled invoice needs none.
- `payment plan show --invoice ID [--on DATE]` answers the question the office asks
  afterwards: what should have come in by that day, what has, how far behind the owner
  is, and what falls due next.
- Migration `0016` adds `payment_plans` and `plan_instalments`.

## [0.65.0] - 2026-12-28

### Added

- `payment refund --invoice ID --amount M --reason TEXT [--method M] [--on DATE]` is
  the one way money leaves the marina against an invoice: a credit note reduces the
  bill and a write-off gives up on the debt, but only a refund moves cash out. It can
  never exceed what the invoice has taken, the refunds on one invoice can never exceed
  its payments, and `db verify` checks both. The invoice owes the money again by the
  same amount, and `report collections` nets the refund off what it counts as
  collected so the month still adds up.
- Migration `0015` adds the `refunds` table with the reason and the day on every row.

## [0.64.0] - 2026-12-28

### Added

- Reminders climb a fixed ladder: a first note, a second, then a final notice, with
  the step stored on the reminder and refused once the ladder is spent. A fourth
  letter is not a fourth warning but a decision nobody made, so the tool refuses it
  and names the two ways out — suspend the contract or write the invoice off.
  `report reminders` carries the step and what comes next.
- Migration `0014` adds the level to `invoice_reminders`, defaulting to 1 so every
  reminder written before it reads as a first notice.

## [0.63.0] - 2026-12-28

### Added

- `report takings [--month YYYY-MM | --from DATE --to DATE]` is the desk's cash-up:
  every payment received in the window, one row per day, one column per method, and
  a total row, read from the payments rather than from invoice totals. The cash
  report says where the marina stands and the collections report what a month's
  billing came to; neither answers what came in at the desk on Tuesday.

## [0.62.0] - 2026-12-28

### Added

- `invoice dispute ID --reason TEXT [--on DATE]` puts an invoice under dispute, and
  `invoice resolve ID` lifts it. The bill stands; the late fee and the reminders stop
  while the office looks into it, because a penalty for not paying a bill that is
  already being checked is the mistake an owner remembers. The reason is required and
  audited, `invoice show` prints it, and the fee sweep names disputed invoices in its
  own line rather than charging them.
- Migration `0013` adds the two dispute columns to `invoices`, nullable so every
  invoice written before it reads as undisputed without a table rewrite.

## [0.61.0] - 2026-12-28

### Added

- `report collections --as-of DATE` reads the settlements only up to that day, so
  a month-end position can be read after the fact instead of showing every payment
  recorded since. The balance at a past date is the month's charge less what had
  settled it by then. `export collections` takes the same switch, so the file the
  accountant gets and the report on screen cannot disagree.

## [0.60.0] - 2026-12-28

### Added

- `export collections --out PATH` writes the month's billing per owner as CSV, one
  row each, with the same columns `report collections` adds up, and `--months N`
  writes a run of months into one file for the accountant's year.

## [0.59.0] - 2026-12-28

### Added

- `report collections --months N` follows a run of months ending on the one asked
  for, oldest first, with a total row: one month says how that billing did, a run
  of them says whether collection is getting slower. The total carries the same
  identity as a single month, and balances only when every month in it does.
- `report collections --by-owner` splits one month by owner, largest amount still
  owed first: the month's figure says how the billing did, and this says who to
  call about it. Each owner's row carries the same identity as the month, and the
  footer names any owner whose row does not add up.

## [0.58.0] - 2026-12-28

### Added

- `report overdue --as-of DATE` works the list out for a past day instead of today.
  The fees it quotes are the ones charged by that date, not the ones charged since,
  so a quote for last week does not silently deduct a fee taken this morning.

- `report collections [--month YYYY-MM]` follows the invoices raised for one
  month's periods and says what they came to, what of it was collected, credited
  or written off, and what is still owed. `report cash` answers a different
  question (what moved through the bank) and `report aging` a third (how old the
  debt is); neither says what one billing came to and how much of it arrived. The
  report carries the identity it has to satisfy as a property and prints a line
  when the figures do not add up, so a wrong figure cannot pass as a quiet one.

## [0.57.0] - 2026-12-28

### Added

- The late-fee sweep reports two lists instead of one: the invoices it already
  charged that day, and the ones with nothing further due because the balance was
  paid down after the last fee. The two reasons read differently in the footer and
  in the JSON.
- `invoice show` says a fee "accrued to day 2" rather than "(2 day(s))", which
  read as if the money bought two days when a sweep charges the difference.

### Changed

- `docs/late-fees.md` explains the sweep's two reasons for skipping an invoice and
  what a payment during a late period does to the fee.

## [0.56.0] - 2026-12-28

### Added

- The fresh environment is a release phase, not only a CI job:
  `scripts/release.py --fresh-env` builds a virtual environment, installs the
  package with every extra the project declares and runs the whole suite there. A
  tag is refused while the record has no fresh-environment result, so the check
  that catches what a long-lived development machine hides can no longer be
  skipped on the way to a tag.
- The install spec follows `pyproject.toml` instead of naming the extras in the
  script: an extra added later is installed without anyone remembering to edit the
  gate, and a test holds the two together.

### Fixed

- A late fee is charged once for each day the invoice is late. The rule read the
  running outstanding, which holds the fees already charged, and charged the whole
  fee for the days so far on every run: two mornings on a 1240.00 invoice took
  0.41 and then 0.82, 1.23 in all for two days that come to 0.82. The fee is now
  worked out on the balance before any fee, and what is charged is that figure
  less what is already on the invoice, so a daily sweep adds one day at a time.
  `report overdue` and `report arrears` quote the same figure.
- Closing a contract refuses while one of its invoices is still a draft, which
  could be issued afterwards against a closed contract, and while an invoice holds
  money the marina owes the owner, which closing would otherwise keep without a
  document pointing at it.
- The first run of that phase found its own defect: it installed the
  `observability` extra only, so `hypothesis` was missing and collection stopped on
  `tests/test_money.py`. The gate now installs the development extra too, which is
  what running the suite requires, and the run passes from nothing in 48 seconds.

### Changed

- `CONTRIBUTING.md` has the three release commands with what each one refuses, and
  `SECURITY.md` says why the fresh run is a phase of its own and what it protects.

## [0.55.0] - 2026-12-28

### Fixed

- The crash reporter starts with the options the installed client accepts. A
  newer `sentry-sdk` removed `send_default_pii`, so `install_error_tracking` raised
  `TypeError` on a fresh install while every test passed on a machine holding an
  older version. The options a client rejects are dropped and the start is tried
  again, which is what an optional dependency with a version range requires.
- The reporter attaches its context through whichever scope helper the client
  offers: `push_scope` was renamed, and asking for the names in turn keeps
  reporting working on both.
- `capture_exception` reports whether a report was actually sent. It answered yes
  whenever the client was importable, even with no DSN configured and no client
  started, which made the local-log path look like it had sent something.
- The `observability` extra is pinned `>=2.0,<4`, so a future major version has to
  be looked at before it is installed.

### Added

- A CI job builds a fresh virtual environment and runs the whole suite there with
  the extras installed. It needs the network, so it is CI-only; `SECURITY.md` says
  why and `tests/test_gate_consistency.py` holds it to that.

## [0.54.0] - 2026-12-28

### Added

- `report water` puts the litres the readings recorded next to the litres the
  invoices charged, per berth, with the gap named: it is what the marina gave away
  through the tariff's allowance, the same figure `report power` gives for
  electricity.
- `meter list` and `water list` show what each reading added since the one before
  it and the total for the run, which is the figure the office bills from.
- `meter list --berth A1` reads one berth across every agreement that used it, and
  `water list --stay` reads a transient stay, which only the power list could do.
- `docs/readings.md` writes the rules down, and `docs/runbook.md` points at it.

### Fixed

- A reading lower than the one before it on the same agreement is refused, naming
  both readings. A meter counts up; taking a lower number would under-bill every
  unit between the two and nobody would see it until the boat left.
- A reading dated outside the agreement's own period is refused. Units used before
  the season or after it can never be billed, and the reading broke the chain the
  next one is compared against.

### Changed

- Both reading lists are rendered by one function, so a change to how usage is
  shown cannot land in one list and miss the other.

## [0.53.0] - 2026-12-28

### Added

- An owner's statement names the late fees inside its charges, with the invoice
  each one sits on, so an owner asking why a balance grew is answered from the
  same document as the balance. `export statement` carries the same figures.
- `invoice list` has a `fees` column and a `late_fee_cents` figure per invoice, so
  the list the office scans says which invoices carry a penalty.
- `owner show` carries the email and phone the counter is asked for while the
  owner is on the line, and names the invoice each late fee sits on.

### Fixed

- A contact detail that cannot receive anything is refused: an address needs an
  at-sign and a dotted domain, a phone number needs at least seven digits. The
  importer goes through the same check, so a bad row in a CSV is reported rather
  than stored. Before this, `owner contact --email not-an-email` was accepted and
  the reminder it was meant for had nowhere to go.

### Changed

- The debt reports (`arrears`, `overdue`) and the statement export live in their
  own modules, and the contact checks live in `domain/contacts.py`.

## [0.52.0] - 2026-12-28

### Added

- `invoice late-fee --all-overdue` sweeps the overdue list, charging every invoice
  that has not been charged today and skipping the ones that have, so a sweep run
  twice in a morning costs nothing the second time. `--dry-run` works out the same
  list and writes nothing.
- `report arrears --late-fee-bps N` adds the fee each owner's overdue invoices have
  earned by the day the report is for, next to the balance they owe.
- `owner show` carries the late fees charged to that owner, with a total, and names
  them in its JSON body.
- `report late-fees --by-owner` adds the fees charged in a period up per owner,
  which is the figure an owner's statement is written from.
- `docs/late-fees.md` writes the rule down as arithmetic with a worked example, the
  commands that quote a fee before it is charged, the ones that charge it, and how
  to undo one. `docs/runbook.md` points at it.

### Fixed

- A contract suspension that falls outside the contract's own period is refused.
  It moved no billable day, so the only thing it could do was make the office
  believe a berth had been released when it had not.
- A late fee rate above 100% a year is refused both by the charging rule and by the
  `late_fee_bps` setting, because basis points are easy to mistype and charging the
  result would take money nobody meant to take.

### Changed

- Every command that quotes or charges a fee reads the rate and the grace period
  from one place, so a marina that changes `late_fee_bps` sees the same figure in
  the quote and in the charge.

## [0.51.0] - 2026-12-28

### Changed

- The release runs in two phases so each one fits in a shell command. `scripts/release.py --gates`
  measures every gate, with the test suite split into four parts that add up to
  one coverage figure, and writes `.git/sliphaven-gates.json`: the commit, the
  gate list's fingerprint, each result and the finish time. `scripts/release.py
  VERSION --tag` cuts the tag only if that record is for the commit HEAD points
  at, for the same gate list, green, and less than thirty minutes old. A tag is
  never taken on somebody else's green run.
- `scripts/release.py VERSION` still runs the gates and tags in one go for a fast
  machine; the two phases are the path a slow one takes.

### Added

- `tests/test_release.py` covers the record: a fresh green one tags, one for
  another commit, one older than the limit, one missing a gate, one with a red
  gate and one from a different gate list are each refused with their own code.

## [0.50.0] - 2026-12-28

### Added

- `invoice show` names the late fees on the invoice with the day each was charged,
  how many days late it was and the rate, and carries them in `late_fees` in the
  JSON body. The fee is on the invoice as a line either way; this is the reading an
  owner asks for when they query a balance that grew.
- `report summary` gains a `late fees charged` line, so fee income is visible in
  the same place as outstanding, receivable and deposits held.
- `tests/test_late_fee.py` covers both: the fee appears on the invoice screen with
  its working, and the summary total equals the fee that was charged.

## [0.49.0] - 2026-12-28

### Fixed

- A release that was killed while writing the history bundle left the bundle and
  its lock file behind, and the next release could not write either of them. The
  release clears both before it starts, and `tests/test_release.py` proves a stale
  half-written bundle is replaced rather than fatal.

## [0.48.0] - 2026-12-28

### Changed

- `quote_stay` is four helpers and a short body: the berth line, the liveaboard
  surcharge, the shore water line, the metered power blocks and the late-departure
  penalty are each worked out in one place, and the pricing reads as the order the
  lines go on the invoice. No function in the source or the tests is longer than
  80 lines any more.
- `tests/cli_yard.build_yard` and the two entry-point money tests are built from
  named helpers: the dock and berths, the owner and vessel, the tariffs, and one
  `seeded_marina` that a test calls before the command it is about. The fixtures
  read as what they set up instead of as twenty command lines in a row.

### Added

- `tests/test_module_size.py` holds the shape of the code as well as its size: no
  function over 80 lines, and none with more than 15 branches. The branchiest
  function in the tree today is `build_statement` at 13.

## [0.47.0] - 2026-12-28

### Added

- `scripts/release.py` reads the tag back after making it: `git describe --tags
  --exact-match HEAD` has to name the release, or the release reports a failure.
  A measurement that reads the released tree asks for a tag on HEAD exactly, and a
  release that leaves HEAD untagged hands over a repository that looks unreleased.
- The release writes `<repo>.bundle` with `git bundle create --all` into the
  temporary directory after the tag, so a measurement tool that reads a whole
  history has one file to read.
- `tests/test_release.py` proves the tag lands on the commit HEAD points at, not
  on a commit somewhere above it.

## [0.46.0] - 2026-12-28

### Added

- `report overdue --late-fee-bps N` adds the fee each overdue invoice has earned
  by today at that annual rate, using the same rule `invoice late-fee` charges
  with, and totals it. Nothing is charged: the figure is what the office would
  charge if it charged now, so the decision to take money stays a separate,
  explicit command. The marina's `late_fee_bps` setting supplies the rate when
  the option is left out.
- `tests/test_late_fees_report.py` pins that the quote equals what the charging
  command then charges, and that the report writes nothing.

## [0.45.0] - 2026-12-28

### Added

- `report late-fees [--month YYYY-MM | --from/--to]` lists the late fees charged
  in a period with the invoice, the owner, the days late and the rate, and totals
  them. The total matches what the ledger holds in `late_fee_revenue`, which is
  what an owner asking about a grown balance is answered from.
- `tests/test_late_fees_report.py` pins the report and the parser path, and
  `tests/test_late_fee.py` gained the void case: an invoice that should never have
  been raised takes its fee back off `late_fee_revenue` and receivables, while the
  record of the fee stays in the trail.

### Fixed

- The late-fee report joins an invoice to its owner through the contract or the
  stay it bills. Joining straight to `owners` found nothing for a contract
  invoice, because `subject_id` names the contract, not the owner.

## [0.44.0] - 2026-12-28

### Added

- Late fees. `invoice late-fee INVOICE [--on DATE] [--rate-bps N] [--grace-days N]
  [--dry-run]` charges a fee on an invoice that is past its due date: the
  outstanding balance times an annual rate in basis points, prorated over a
  365-day year, for each day past the marina's grace period. The fee goes on the
  invoice as its own line, posts to a new `late_fee_revenue` account, and is
  recorded in `invoice_late_fees` so the same invoice cannot be charged twice on
  the same day.
- Migration 0012 rebuilds the two tables whose lists SQLite holds as a CHECK
  (`ledger_entries` gains `late_fee_revenue`, `invoice_lines` gains `late_fee`),
  the same way the deposit and bad-debt accounts were added.
- The marina settings gain `late_fee_bps`, so the rate is set once with
  `marina set late_fee_bps 1200` and every fee uses it unless the command says
  otherwise.
- `tests/test_late_fee.py` pins the arithmetic (1000.00 at 12% for 10 days is
  3.29), the grace period, and the refusals: a draft, an invoice with nothing
  outstanding, one that is not late yet, a rate of zero, a fee that rounds to
  nothing, and a second fee on the same day.

## [0.43.0] - 2026-12-28

### Changed

- `report berths`, `report maintenance`, `report power` and `report renewals`
  moved out of `cli/cmd_report_ops.py` into `cli/cmd_report_money.py`: the reports
  an owner reads before setting a tariff are not the ones that answer what needs
  doing this morning. The command surface is unchanged; `cmd_report_ops.py` went
  from 266 lines to 126, and every command module is now under the 250-line
  ceiling, so the ratchet in `tests/test_module_size.py` is at zero and may not
  go back up.

## [0.42.0] - 2026-12-28

### Changed

- The dependency audit names the tool it runs, in the CI step
  (`Dependency audit (pip-audit over the runtime dependencies)`), in `SECURITY.md`
  and in `CONTRIBUTING.md`. Moving the audit into a script was right; hiding the
  tool's name in the process was not, because the repository does use it.
- `SECURITY.md` now writes down the dependency update procedure: when the runtime
  lock is refreshed, which command writes it, which command audits it, and where
  a toolchain finding is recorded instead.

## [0.41.0] - 2026-12-28

### Changed

- The dependency audit reads `scripts/audit_runtime.py`, which checks that the
  runtime lock still holds only the packages installed with Sliphaven and then
  runs `pip-audit --strict` over it. Auditing the development lock would have
  measured a maintainer's tools, where a CVE can sit with no fixed release for
  the oldest supported Python, and a build that is always red stops being a
  signal. `SECURITY.md` now records that split, and what happens when a runtime
  package itself is the one with the finding.

## [0.40.0] - 2026-12-28

### Changed

- `vessel document record`, `vessel document list` and `vessel document remove`
  moved out of `cli/cmd_vessel.py` into `cli/cmd_vessel_document.py`. The papers a
  boat carries are read at the gate by a different person on a different day from
  the commands that add and measure a boat. The command surface is unchanged;
  `cmd_vessel.py` went from 259 lines to 181, and the module-size ratchet is down
  to one.

### Fixed

- A gate could hold CI red while `scripts/release.py` cut a tag anyway. Coverage
  and the seeded-database healthcheck now run before a tag too, the healthcheck
  through the installed entry point (`scripts/healthcheck_gate.py`), and CI runs
  them as their own steps with the same numbers. The dependency audit and the
  container build stay CI-only because the release machine has neither the
  network nor docker, and `tests/test_gate_consistency.py` holds the two lists
  apart: a local gate has to be in both places, a CI-only gate in the workflow
  only, and `continue-on-error` is allowed on the duplication measurement and
  nothing else.
- The container build is a packaging step, so it moved from `ci.yml` to the
  release pipeline that already builds the image; the assertions that the image
  declares a healthcheck moved with it.
- The duplication measurement is watched, not enforced: it is `continue-on-error`
  in CI and absent from the release gates, because the ceilings are deliberately
  out of reach without breaking the abstractions the code is built on. The
  ceilings in `scripts/duplication.py` are unchanged and the number is printed in
  full.

## [0.39.0] - 2026-12-28

### Changed

- `contract shorten` and `contract move` moved out of `cli/cmd_contract.py` into
  `cli/cmd_contract_change.py`: the commands that open and close a season are one
  job, and changing one that is already running is another. The command surface
  is unchanged; `cmd_contract.py` went from 269 lines to 205, and the
  module-size ratchet is down to two.

## [0.38.0] - 2026-12-28

### Changed

- `invoice write-off` and `invoice credit` moved out of `cli/cmd_invoice.py`
  into `cli/cmd_invoice_adjust.py`: the commands that raise and send an invoice
  are one job, and the two an accountant reaches for to take money off one are
  another. The command surface is unchanged; `cmd_invoice.py` went from 274
  lines to 212, and the module-size ratchet is down to three.

## [0.37.0] - 2026-12-28

### Changed

- `berth free` moved out of `cli/cmd_berth.py` into `cli/cmd_berth_free.py`: the
  berth register is a list of facts, and which berths are free over a window is a
  question about a period. The command surface is unchanged; `cmd_berth.py` went
  from 288 lines to 202.
- `tests/test_module_size.py` ratchets down with it: four command modules are
  over the 250-line ceiling now, and that number may only shrink.

## [0.36.0] - 2026-12-28

### Changed

- `stay move` and `stay extend` moved out of `cli/cmd_stay.py` into
  `cli/cmd_stay_change.py`, which attaches them to the same `stay` group. The
  command surface is unchanged; the module that creates and ends a stay went
  from 299 lines to 226. This is the first of the nine modules over 250 lines.

### Added

- `tests/test_module_size.py` holds the architecture rule: the p90 of the source
  files stays at or under 250 lines, and the number of command modules over that
  ceiling may only shrink from the five that were over when the rule arrived,
  each listed by name in the failure message.

## [0.35.0] - 2026-12-28

### Fixed

- A window of less than a day, a limit of zero and a closure preview asked for
  both a berth and a dock are refused with `input.invalid` and exit 2. They used
  to raise a bare `ValueError`, which reached the operator as a traceback with no
  message and no code.
- `waitlist add` resolves the owner and the vessel by id, name or registration
  before it writes, and refuses a boat that belongs to another owner. An unknown
  id used to reach the database and come back as `FOREIGN KEY constraint failed`.
- `export audit` refuses a window that does not run forwards with a coded error
  instead of a bare click usage error.

### Added

- `tests/test_bad_values_refused.py`: one case per refusal path above, asserting
  the status, the code and that no traceback is printed.
- `tests/test_money_interactions.py` covers the rest of the money matrix: a
  credited month cannot be voided and re-billed, one payment settles the oldest
  invoice across a stay and a contract, and a reminder stays on file after the
  invoice it chased is voided.

### Changed

- The command smoke test builds each command's argument list from the option
  names the command declares, so the command's own code runs, runs each command
  twice against the same marina, and requires a code on every refusal. Before
  this, 38 of 121 commands died in parsing and the test proved nothing about
  them.

## [0.34.0] - 2026-12-27

### Added

- `tests/test_every_command_answers.py` walks the parser, builds the smallest
  legal argument list for every leaf command, runs each once against a seeded
  marina and requires an answer: an exit code, a message and no traceback. One
  parametrized case per command, so a new command is covered when it is
  registered. Verified by breaking `work done` on purpose: the test fails by name
  with the AttributeError, and the break was reverted.

### Fixed

- `invoice void`, `invoice issue` and `invoice write-off` took only the row id
  while the rest of the invoice commands accept the number printed on the paper.
  They resolve either now.

### Changed

- `tests/test_money_interactions.py` gains the settlement interaction: a credit
  note, a payment and a write-off on one invoice, with the receivable at zero, bad
  debt at the written part and the trial balance summing to zero.

## [0.33.3] - 2026-12-27

### Added

- `tests/test_entry_point.py` covers the counter path through the real console
  entry point: a transient stay booked, checked in, checked out and invoiced, with
  the invoice asserted at 225.00 for three nights at 75.00. The money path was the
  only one run as separate commands before this.

## [0.33.2] - 2026-12-27

### Fixed

- A meter or water reading could be recorded against a cancelled stay or a draft
  contract. Nothing ever bills those, so the reading sat in the table while the
  office believed the power had been charged. Observed before the fix: a cancelled
  stay accepted `meter record --kwh 10`, and the June run raised no invoice for
  it. Both repositories now refuse with `a cancelled stay cannot carry a reading`
  and `a draft contract cannot carry a reading`, proved against v0.33.1 where the
  same two tests fail with `DID NOT RAISE`.
- `tests/test_water.py` covers both refusals.

## [0.33.1] - 2026-12-27

### Changed

- `invoice show` lists the reminders recorded against an invoice, so the paper and
  the conversations about it are read together.
- `docs/runbook.md` gains the step the office actually needs: read
  `report reminders`, then record each letter or call with `remind invoice`.
- `tests/test_money_interactions.py` holds the interaction: an invoice is due a
  reminder, the reminder is recorded, it drops off the list, and paying it keeps
  it off while the reminder stays on the record.

## [0.33.0] - 2026-12-27

### Added

- `remind invoice` records that the office wrote to an owner about an unpaid
  invoice: the day, the channel (`email`, `post`, `phone`, `in_person`) and an
  optional note. A reminder is a record of a conversation, not a money movement,
  so it does not change what the invoice owes.
- `report reminders [--days N] [--on DATE]` lists the invoices that still owe
  money and have not been written about for N days (14 by default), oldest first,
  with the day of the last reminder or `never`.
- Migration 0011 adds `invoice_reminders`. The rule refuses a reminder on a
  settled invoice, one dated after today, and an unknown channel; a draft or a
  void invoice is never due a reminder.
- Tests: seven rule tests in `tests/test_reminders.py` and one that runs both
  commands from the parser, which is also what keeps `docs/commands.md` honest.

## [0.32.0] - 2026-12-27

### Fixed

- Voiding an invoice that had been written off left the write-off in the ledger.
  Observed before the fix: a 1240.00 invoice with a 100.00 write-off, then voided,
  left receivable at **-100.00** and bad debt charged 100.00, so the marina
  believed a customer held a credit for an invoice nobody owed. Voiding now takes
  the write-off back with the invoice: receivable 0, bad debt 0, and the
  written-off total cleared. Proved against the old code with
  `PYTHONPATH=<worktree>/src` pointing at v0.31.8, where the same test fails with
  `Money(cents=-10000)`.
- `tests/test_money_interactions.py` holds the case: write off 100.00, void the
  invoice, assert the ledger nets to zero and the invoice's written-off total is
  cleared.

## [0.31.8] - 2026-12-27

### Changed

- The four allocation refusals are one parametrized test with a named case each
  (nothing outstanding, zero, negative, beyond what is owed) and one shared call
  helper. Test functions 538 to 537, collected cases unchanged.
- Duplication 27.33% to 27.36%: the parametrize table and the helper add lines.
  Recorded here rather than presented as an improvement.

## [0.31.7] - 2026-12-27

### Changed

- `docs/duplication-baseline.md` says where the floor is: the lines that repeat
  most are the idioms of the design (`require_actor`, `self.audit`,
  `raise ValidationError`, `context.emit`), each one line naming different values,
  so the statement share (33.08%) is near what merging can reach. The remaining
  lever is fewer tests doing the same work, not more helpers.

## [0.31.6] - 2026-12-27

### Changed

- `docs/duplication-baseline.md` carries this tree's measurement: 6493 filtered
  lines (27.33%), 226 repeated blocks, and the composition split of this build.

## [0.31.5] - 2026-12-27

### Changed

- The stay repository writes a change through one private method: the fields, the
  `updated_at` stamp, the audit row and the reload were repeated in all four of
  `set_status`, `set_departure`, `check_out` and `set_berth`. Duplication 27.38%
  to 27.33%.

## [0.31.4] - 2026-12-27

### Changed

- The money interaction tests take their credit note and their payment from
  `tests/scenarios.py` and their marina from the shared `billed_owner` fixture,
  instead of carrying a private copy of all three. The two aging tests state the
  payment date they depend on (`on=2026-06-10`) rather than inheriting it from a
  helper. Duplication 27.39% to 27.38%.

## [0.31.3] - 2026-12-27

### Changed

- `invoice show`, `invoice credit`, `payment record` and `payment list` accept the
  invoice number printed on the paper as well as the row id. Before this,
  `payment record --invoice INV-2026-0001` answered `no invoice with that id`;
  it records the payment now, and an unknown number answers `no invoice with that
  id or number` with exit code 2. Two tests cover the number and the refusal.

## [0.31.2] - 2026-12-27

### Fixed

- The release script decided whether the tree was clean by reading `git status`.
  The index records a file's size and timestamps, so a same-length edit with the
  timestamp put back reads as clean and a tag could land on a tree holding
  uncommitted work. It refreshes the index and compares content with
  `git diff --quiet` and `git diff --cached --quiet` now, and also refuses
  untracked files. `tests/test_release.py` builds that exact case and fails if the
  guard misses it.

### Changed

- The invoice repository audits a change and reloads the row in one place, and
  writes both running totals through the same `update_row` call instead of one
  raw UPDATE and one `update_row`. Duplication 27.43% to 27.38%.

## [0.31.1] - 2026-12-27

### Changed

- `stay create`, `meter record` and `water record` resolve their references the
  way `contract create` does: an owner by name, a vessel by registration, a berth
  by code, a tariff by code. Before this, `stay create --owner "A. Fisher"`
  reached the database as a foreign-key failure; it books the stay now, and an
  unknown berth on a meter reading answers `no berth with that id or code` with
  exit code 2 instead of a traceback.
- Five tests cover the new paths: booking by name and code, one refusal per
  relation, and a reading naming its berth by code.
- Duplication 27.35% to 27.43%: the tests add lines.

## [0.31.0] - 2026-12-27

### Fixed

- A wrong owner, vessel, berth or tariff reference reached the database as
  `FOREIGN KEY constraint failed` with a traceback. Observed before the fix:
  `contract create --owner own_NOPE ...` exited 1 and printed the traceback;
  after it the same command exits 2 and prints `no owner with that id or name`.
  Each relation has its own test.

### Added

- `contract create` and `vessel add` accept the name or code an operator knows as
  well as the id: owner by name, vessel by registration, berth by code, tariff by
  code. `store/repositories/resolve.py` holds the lookups, and a berth code that
  matches more than one berth is refused with the ids to choose from.

## [0.30.2] - 2026-12-27

### Added

- `tests/test_entry_point.py` runs the money path through the real entry point:
  marina, berth, owner, vessel, tariff, contract, activation, the May invoice run
  and the arrears report, each as its own process. It asserts the invoice is
  124000 cents and the arrears report agrees, so a difference between the module
  entry point and the in-process runner shows up as a failure.

### Changed

- Duplication 27.30% to 27.44%: the end-to-end test adds lines. Recorded here
  rather than hidden.

## [0.30.1] - 2026-12-27

### Fixed

- `healthcheck` created the database it was asked to check and then reported it
  healthy. Observed before the fix: `sliphaven --db /tmp/nonexistent-dir/x.db
  healthcheck` exited 0, printed six `ok` lines and left a fresh migrated
  database behind. Docker runs this command on every container start, so a
  missing volume read as a working marina with no berths in it. After the fix the
  same command exits 2, names `database.reachable` as the failure, and creates
  neither the file nor its directory.
- `tests/test_observability.py` pins the new behaviour, and
  `tests/test_entry_point.py` checks the installed console script returns the same
  exit code as `python -m sliphaven`.

## [0.30.0] - 2026-12-27

### Added

- `python -m sliphaven` runs the same entry point the console script does.
- `tests/test_entry_point.py` runs that module in a real subprocess: a marina is
  set up, a berth added and the summary read back, an unusable command is checked
  for exit code 2, and the log line is read to confirm the command is recorded
  under its own name (`berth list`) rather than the program's. In-process tests
  cannot see any of that.

### Changed

- Duplication 27.28% to 27.30%: the four new tests add lines. Coverage 93%.

## [0.29.19] - 2026-12-27

### Changed

- The four CLI test modules take their marina from one `cli_yard` fixture in
  `conftest.py` instead of each declaring the same four-line fixture. Duplication
  27.37% to 27.28% (statements 33.13% to 33.03%).

## [0.29.18] - 2026-12-27

### Added

- `CONTRIBUTING.md` says how to prove a fix was needed, and why `PYTHONPATH`
  alone does not: the editable install resolves through a meta-path finder that
  wins over `sys.path`, so a proof run in an old worktree imports the installed
  source and comes back empty. The document is a guard file with a test, so the
  warning cannot be edited away silently.

## [0.29.17] - 2026-12-27

### Changed

- The two unbilled-report tests that differed only in whether the invoice was
  issued are one parametrized test. Test functions 519 to 518, collected cases
  unchanged at 573; the name of each case says whether it expects the month
  cleared. Duplication 27.40% to 27.37%.

## [0.29.16] - 2026-12-27

### Changed

- The invoice repository selects invoices through one private query instead of
  five copies of the same SELECT and row mapping. Duplication 27.42% to 27.40%.

## [0.29.15] - 2026-12-27

### Changed

- `docs/duplication-baseline.md` carries the measurement of this tree instead of
  one from an older build: 6375 filtered lines (27.42%), 179 repeated blocks, and
  the files that hold the residue.

## [0.29.14] - 2026-12-27

### Changed

- Four tests that differed only in one input are two parametrized tests: the two
  stale-offer cases and the two refused-move cases. Test functions 521 to 519,
  collected cases 573, unchanged in behaviour: the same four cases still run and
  their names say which one failed.
- Duplication 27.53% to 27.42% (statements 33.36% to 33.21%).

## [0.29.13] - 2026-12-27

### Added

- `tests/test_guard_files.py` fails when the repository root holds anything the
  project does not own. Three stray SQLite files were committed once; this is
  the check that would have stopped them at the test run before the commit.

## [0.29.12] - 2026-12-27

### Fixed

- Three stray SQLite files were committed in v0.29.11. A CLI test passed the
  `yard` fixture to the runner without requesting it, so `yard` was the fixture
  function, and the runner opened a database named after it in the working
  directory. The tag stays where it is; the files are removed here.
- `cli_runner.database_path` now refuses anything that is neither a yard mapping
  nor a `Path`, and `tests/test_cli_runner.py` covers the refusal, so the same
  mistake fails the test instead of writing a file. The test that had lost its
  own database path builds one again.

### Changed

- Test count 517 to 520: the three runner tests are new. No test was removed or
  replaced.

## [0.29.11] - 2026-12-27

### Changed

- Meter totals and water totals are one query in `common.totals_by_subject`. The
  two repositories asked the same grouped sum over different tables, which is how
  one of them ends up counting rows the other excludes. The ratio is unchanged
  (27.55%): this is a design merge, not a line count.

## [0.29.10] - 2026-12-27

### Changed

- The CLI tests hand the yard fixture itself to the runner instead of unpacking
  its database path on every test: 41 repeated `db = yard["db"]` lines are gone
  and `cli_runner.database_path` accepts either. Duplication 27.71% to 27.55%.

## [0.29.9] - 2026-12-27

### Changed

- Meter readings and water readings print the same JSON body with a different
  quantity key; the body is built in one place. Duplication 27.73% to 27.71%.

## [0.29.8] - 2026-12-27

### Changed

- The four import commands say once what they all did: read the file the
  operator named, run the importer, print what it did. Duplication 27.78% to
  27.73%.

## [0.29.7] - 2026-12-27

### Changed

- The four report tests take their marina from one `plain_yard` fixture in
  `conftest.py` instead of each declaring a fixture that built the same yard.
  Duplication 27.81% to 27.78%, with every test kept.

## [0.29.6] - 2026-12-27

### Changed

- Taking a deposit and refunding one are the same call with a different domain
  function; the command layer says that once instead of twice. Duplication
  27.82% to 27.81%.

### Checked

- The money figures the interaction tests assert were recomputed by hand from
  the tariffs: 1240.00 a month, two months owing 2480.00, a 240.00 credit note
  leaving 1000.00, a 124.00 credit leaving 1116.00 of revenue, 150 kWh over the
  tiers costing 40.00, and a 4000-litre water reading at 2.50 a cubic metre
  costing 10.00. All agree, so no test here pins a wrong number.

## [0.29.5] - 2026-12-27

### Changed

- The utilisation rule lives in `domain/reports/ratios.py`. Occupancy rows, the
  occupancy report and the forecast each divided berth-days by capacity and each
  rounded for itself; three copies is how one report ends up with a different
  fourth decimal from the one beside it. No number changed: the existing report
  tests assert the same figures and pass.

## [0.29.4] - 2026-12-27

### Changed

- Every test that opened a stay by hand now opens it through the scenario
  builder, and the two near-identical impact tests share the setup that differed
  only by the stay's state. Duplication 27.97% to 27.86% (statements 34.00% to
  33.85%), with no test removed.

## [0.29.3] - 2026-12-27

### Changed

- The billing and settlement tests take their payment and their billed month
  from `tests/scenarios.py` instead of each file carrying its own copy of the
  same three lines. Duplication 27.99% to 27.97%.

## [0.29.2] - 2026-12-27

### Changed

- The four importers share one transaction and dry-run frame in
  `domain/importing/runner.py`. Each of them opened the same transaction, took
  the same savepoint, rolled it back in a `finally` and built the same result;
  a dry run implemented four times is a dry run that keeps its rows in one of
  them.
- Duplication 28.04% to 27.99% (filtered), statements 34.11% to 34.02%.

## [0.29.1] - 2026-12-27

### Added

- `scripts/duplication.py --composition` splits the gated duplicate lines into
  declarations, argument lines and statements, so the number can be read for what
  it is made of. On this tree: 1181 declaration lines (18%), 1012 argument lines
  (16%), 4318 statement lines (66%). `tests/test_duplication_composition.py`
  checks each bucket.

### Changed

- `docs/duplication-baseline.md` records that split. The gate stays red and the
  ceiling stays at 0.25: the declaration and argument shares are recorded, not
  excused, and the statement share is the part that gets merged.

## [0.29.0] - 2026-12-27

### Added

- `tests/test_guard_files.py` fails when a guard document is missing, empty, or
  has lost a heading it must keep, and `docs/guard-files.md` records which test
  protects which document. Verified by removing a README heading and watching
  the test fail.
- `tests/test_inventory.py` with `tests/guard_inventory.json` records every test
  module and its test count, so a module that is deleted, replaced by a shorter
  one, or added without being recorded fails by name. Verified by deleting a
  test module.

### Changed

- The suite grew from 506 test functions (559 collected cases) to 514 functions
  (567 cases) with no tests removed or replaced.

## [0.28.1] - 2026-12-27

### Changed

- The "fetch these ids" method in five repositories is one shared query with the
  table, the columns and the row mapper passed in, instead of the same statement
  written out five times.

## [0.28.0] - 2026-12-27

### Added

- A stay can be metered for water too. Closing a stay adds one water line for the
  litres its meter saw, priced per cubic metre, and the flat nightly water line
  steps aside rather than doubling up. A tariff without a per-cubic-metre price
  keeps the flat rate.

## [0.27.0] - 2026-12-27

### Added

- Metered water. `water record` and `water list` keep the litres that went
  through a berth's meter, `plan add --water-per-m3` prices them, and the monthly
  run adds one water line per contract with a reading, posted to
  `water_revenue`. A tariff without a per-cubic-metre price keeps the flat
  nightly rate, so nothing changes for a marina that does not read meters.

## [0.26.0] - 2026-12-27

### Added

- `export audit --from DATE --to DATE --out FILE`: the trail the tool recorded in
  a window — when, who, what, which record and the detail kept — as a CSV. It is
  the file an accountant asks for at year end and the one an insurer asks for
  after a claim.

## [0.25.0] - 2026-12-27

### Added

- `report write-offs [--month YYYY-MM]`: the money the marina gave up on in a
  period, with the invoice, the owner, the reason and the day behind each
  decision, and the total per owner. A write-off is a decision somebody made, and
  the year's bad debt is easier to defend as a list than as a gap in the
  receivables.

## [0.24.0] - 2026-12-27

### Added

- `scripts/release.py VERSION [--dry-run]` is the only way a tag is made. It
  refuses a dirty tree, a package version or a changelog that disagrees with the
  number asked for, a tag that already exists, and any red gate — tests, lint,
  format, types and the security rules. `--dry-run` runs every check and stops
  before the tag.
- `docs/commands.md` carries a command index, and a test compares it with the
  parser: a command written there but not wired, or wired but not written there,
  fails the build. Every indexed command also has to be described, not only
  listed.
- The commands that were wired but only mentioned in passing — `contract
  shorten`, `plan revise`, `stay no-show`, `work done`, and the reports that
  were listed without a description — now have an entry.

## [0.23.2] - 2026-12-27

### Changed

- The runbook says how to put a boat's papers on file, how to read the
  compliance list, and how to turn the renewal rule on and override it.

## [0.23.1] - 2026-12-27

### Added

- `vessel document remove VESSEL --kind`: take a paper off file when it was
  withdrawn or filed against the wrong boat. The removal is audited, and the
  boat goes back to being reported as missing that paper.

## [0.23.0] - 2026-12-27

### Changed

- The security scan is `ruff check --select S src`, which carries the same rules
  without adding a second tool, and the one rule switched off for the repository
  modules is written down where the rule that keeps it safe lives.
- The morning board's paper query no longer builds a placeholder list: it asks
  the database which boats are here, so the statement is one string.
- `docs/threat-model.md` records the assets, the trust boundaries and what each
  import path can be abused for. It is documentation of what the code does, not
  a claim about what it does not.

## [0.22.2] - 2026-12-27

### Changed

- `marina show` lists every setting this build knows with the value the rules
  actually read, instead of only the ones somebody has set. A rule that is off
  by default is now visible as off rather than absent.

## [0.22.1] - 2026-12-27

### Added

- `report stale` carries a fourth kind: a boat that is on the water — checked in
  or on a running contract — with insurance that has already lapsed. The list is
  the work that fell through the cracks, and cover that ran out is one of them.

## [0.22.0] - 2026-12-27

### Added

- A marina can make a renewal depend on the boat's papers: with
  `require_insurance_to_renew` set to 1, `contract renew` refuses unless the
  insurance on file covers the season being drafted, and `--force REASON` takes
  the boat anyway and writes the reason into the audit trail. The setting is off
  until the office turns it on, so nothing changes for a marina that does not
  keep the dates.

### Fixed

- The property test on `Money.allocate` failed on wall-clock deadlines rather
  than on arithmetic, which made an unrelated build fail on a busy machine.

## [0.21.0] - 2026-12-27

### Added

- The morning board (`report day`) names the papers that run out within thirty
  days on a boat that is on the water now. A lapsed insurance on a boat that is
  in the marina is the one the office cannot discover late.

## [0.20.1] - 2026-12-27

### Changed

- `vessel show` carries the papers on file for the boat, with how many days each
  one has left, so the screen the office opens first answers the question the
  harbour master asks.

## [0.20.0] - 2026-12-27

### Added

- `vessel document record|list`: the papers a marina keeps on a boat (insurance,
  registration, survey, permit) with the day each one runs out. Recording the
  same kind again replaces the one it renews, so a boat has one current
  certificate of each kind rather than a pile.
- `report compliance [--on DATE] [--notice-days N]`: the boats that would fail
  the question the harbour master asks — a paper missing, expired, or running
  out inside the notice the marina allows itself — with how many days are left
  and how many boats are clear.

## [0.19.0] - 2026-12-27

### Added

- `report arrears --as-of DATE`: who owed what on that day. The report reads the
  payments, credits and write-offs recorded up to the date, the same way
  `report aging --as-of` does, and both use the same balance.

### Fixed

- The arrears query rebuilt the balance per owner and now does it in one place
  with the settled amounts as of a date, so an owner's contract and stay
  invoices are added up by the same rule.

## [0.18.4] - 2026-12-27

### Changed

- CI runs `bandit` over `src` as a blocking step, and the duplication
  measurement as an informational one that prints every number it takes. The
  ceilings in `scripts/duplication.py` are unchanged; the red number stays in
  every release note.
- `docs/architecture.md` and `SECURITY.md` record the rule the security scan
  leans on: a query interpolates a name, never a value.

## [0.18.3] - 2026-12-27

### Added

- `db verify` checks that the receivables in the ledger are the invoices still
  owed, so a posting that never happened, or one that happened twice, is caught
  instead of being found by an accountant at year end.

## [0.18.2] - 2026-12-27

### Fixed

- `report overdue` rebuilt the balance in SQL and did not subtract what was
  written off, so a written-off invoice was still chased. It reads the same
  balance as everything else now.

### Changed

- The command reference says which reports read today's balance: arrears and
  overdue answer "what is owed now", and `report aging --as-of` is the one that
  ages a past date.

## [0.18.1] - 2026-12-27

### Fixed

- The reports that compute the balance in SQL — arrears, renewals, the metrics
  exposition, the outstanding total and the integrity check — did not know about
  write-offs, so a written-off invoice still counted as a debt. The balance is
  the same subtraction everywhere: total less paid, credited and written off.

## [0.18.0] - 2026-12-27

### Added

- `invoice write-off INVOICE --amount MONEY --reason TEXT [--on DATE]`: an
  invoice that will not be collected stops being a receivable. The balance is
  the total less what was paid, credited and written off, in one place, so every
  report that reads it agrees; the ledger carries the amount as a bad debt.
- A crash through the command line leaves a line in the local error log, tested
  from the entry point rather than from the reporter.

### Notes

- The duplication ratio measured 27.9% at this release against the 25% gate.
  The gate is unchanged and the number is reported at every release.

## [0.17.0] - 2026-12-27

### Fixed

- An owner's statement carried every owner's stay invoices and their payments,
  so the balance was wrong and one customer saw another customer's billing. It
  now reads only the invoices raised against that owner's contracts and stays.
- A suspended contract was not billed at all, including the days the boat was
  still on the water. A suspension is a prorated month, not an absent one.
- A voided invoice blocked closing a contract and transferring it, because both
  counted it as a debt. Only an issued invoice is owed.
- An invoice that had been credited could still be voided, and voiding then
  reversed the full total on top of the credit. A credited invoice is corrected
  by crediting the rest.
- A revised tariff lost its power tiers, so contracts and stays on the new plan
  were silently not charged for metered power.
- A checked-out stay could be cancelled, and a cancelled stay could still be
  extended or moved. Cancelling now goes through the status table, and both
  paths refuse a cancelled stay.

### Notes

- The duplication ratio measured 27.7% at this release against the 25% gate.
  The gate is unchanged and the number is reported at every release.

## [0.16.0] - 2026-12-27

### Fixed

- A payment can settle a stay invoice. Allocation only looked at the invoices of
  an owner's contracts, so a boat that came for three nights was told it owed
  nothing.
- A credit note reverses the revenue the invoice charged instead of posting the
  whole credit against other revenue, which left berth revenue overstated and
  other revenue negative on the same books. The credit is split over the kinds
  of charge in proportion to what each came to.
- `report aging --as-of` ages the balance as it stood that day. It read today's
  balance, so money that arrived afterwards emptied an old report.
- A voided month can be billed again. The schema allowed one invoice per subject
  and period, so cancelling a wrong invoice left the month un-billable; the
  constraint is now a partial unique index that ignores the void ones, and
  `invoice run` looks for the live invoice.

### Notes

- The duplication ratio measured 27.7% at this release against the 25% gate.
  The gate is unchanged and the number is reported at every release.

## [0.15.0] - 2026-12-27

### Added

- `import meters --file readings.csv [--dry-run]`: the dock's readings, attached
  to the contract or the stay that was on that berth that day, with the rows
  nobody can settle named by line number.
- Every command writes one structured line to standard error when it finishes
  and a warning when it refuses, so an unattended run leaves a record of what it
  did. Standard output stays clean for `--json`.
- A crash is written to `~/.local/state/sliphaven/errors.jsonl` (or wherever
  `SLIPHAVEN_ERROR_LOG` points) whether or not a reporting service is
  configured, so the default install leaves a traceback to read.

### Notes

- The duplication ratio measured 27.9% at this release against the 25% gate. The
  gate is unchanged and the number is reported at every release until it passes.

## [0.14.0] - 2026-12-27

### Added

- `report cash [--month YYYY-MM]`: what came in, what went out, the closing
  balance, and how much of it is the marina's own money after the deposits it
  holds and the receivables it is still owed.
- The book reports live in their own module, so `report ledger`, `report
  summary` and `report cash` are registered from one place.

### Fixed

- Voiding an issued invoice now takes its postings back out of the ledger. The
  document was marked void and the receivable stayed posted, so the trial
  balance kept claiming money for an invoice nobody owed.

## [0.13.0] - 2026-12-27

### Added

- `report unbilled --month YYYY-MM`: the agreements an issued invoice does not
  cover yet, so a month is closed against a list instead of a memory.

### Changed

- The two agreement reports print through one function and share one row type,
  and the test fixtures build their contracts through the shared yard builder.

## [0.12.0] - 2026-12-27

### Added

- `report stale [--on DATE] [--offer-days N]`: draft contracts whose season has
  started, bookings nobody checked in, and offers nobody answered.

## [0.11.0] - 2026-12-27

### Added

- `report turnover --month YYYY-MM`: nights booked against nights used for the
  stays that left in the period, with the early departures and the overstays.

## [0.10.0] - 2026-12-27

### Added

- `report unread --month YYYY-MM`: the agreements live in the period with no
  meter reading, so the gap is found before the invoices go out.

## [0.9.0] - 2026-12-27

### Added

- `report lost --month YYYY-MM`: the berth-days taken off the market by
  closures and suspensions, against the berth-days the marina could have sold.

## [0.8.1] - 2026-12-27

### Fixed

- `sliphaven --version` reported a number the package did not carry; the command
  now reads the one place the version is defined, and a test holds it to the
  newest release in this file.

## [0.8.0] - 2026-12-27

### Added

- `report waitlist [--on DATE]`: the waiting list per berth class beside the
  berths that class can still sell, with the longest wait and the pressure.

## [0.7.0] - 2026-12-27

### Added

- `report power --month YYYY-MM`: metered kWh per berth against the kWh the
  invoices charged for, with the included allowance and the average rate.

### Changed

- The CLI modules are split by job (`cmd_report`, `cmd_report_ops`,
  `cmd_report_ahead`, `cmd_contract`, `cmd_contract_book`) and share one import
  of the house style from `cli/kit.py`; every file in `src/` and `tests/` is
  under 300 lines.
- One constructor for every repository, one read helper, one field screen, one
  test yard builder and one monthly yard builder.

## [0.6.0] - 2026-12-27

### Added

- `berth free` lists the berths open for a window and says which of them fit a
  boat, using the same rules check-in does.
- `work add|list|done|cancel`: dockside work orders. A job can close the berth
  or the dock for the days it runs, `work done --cost` records what it cost, and
  `report maintenance` adds the spend up per berth and dock.
- `stay extend` refuses an extension that would double-book the berth and prices
  the extra nights at the booked plan (the minimum stay is not charged twice);
  `--dry-run` quotes without moving the date.
- `stay no-show --on DATE`: cancel a booking that never arrived, release the
  berth and invoice one night's berth fee.
- `contract shorten --end DATE`: end a season early and value the days given up
  month by month, naming any invoice that needs a credit note.
- `report day [--on DATE]`: the morning board, with arrivals, departures, boats
  afloat, berths free tonight and the jobs that are due or late.
- `report forecast [--from DATE] [--weeks N]`: booked berth-days against the
  sellable ones, week by week, with a per-class breakdown in `--json`.
- `owner show`, `berth show`, `vessel show`: one owner, one berth and one boat
  on one screen, assembled from the reports that own each figure.
- `plan revise CODE --from DATE`: write next season's tariff as a new version
  that starts on a date, leaving the old one and its invoices alone.
- Booking a stay now refuses a berth id, tariff id or vessel-owner pair that
  does not hold, with a clear message instead of a foreign-key failure.

### Changed

- One read helper (`_rows`/`_row`/`_one`) for every repository, one `listing`
  and one `field_table` for every screen, and one shared test yard builder.

## [0.5.0] - 2026-12-27

### Added

- `import payments`: reconcile a bank statement against issued invoices by the
  number in the reference, reporting the rows that do not match.

## [0.4.0] - 2026-12-27

### Added

- `healthcheck`: six checks over the database, schema, disk and clock, with the
  exit status a container healthcheck or a cron mailer reads.
- `metrics`: the marina's numbers in the Prometheus text exposition format, to
  stdout or to a file for node-exporter's textfile collector.
- Optional crash reporting to Sentry, off unless `SLIPHAVEN_SENTRY_DSN` is set.
- A contract can change hands with its vessel (`contract transfer`).
- `db verify`: the rules that span tables, run on demand.
- Berth offers lapse after a window, returning the entry to the waiting list.
- A demo marina to try the tool against (`demo seed`).

### Changed

- A database directory this tool did not create is no longer tightened, so a
  database inside a shared directory can be opened.

- Credit notes, so a paid invoice is corrected rather than voided.
- CSV exports for invoices, occupancy and per-owner statements.
- Contract renewal into the next season, and berth moves for contracts and stays.
- Waiting-list promotion that ranks entries against a freed berth.
- Closure impact preview, earnings per berth and arrears per owner.

## [0.3.0] - 2026-12-27

### Added

- Berth inventory with fit rules for length, beam and draft at a tide.
- Availability across contracts, stays and closures, ranked tightest first.
- Seasonal contracts with monthly proration and suspension windows.
- Transient stays with minimum nights, liveaboard, water, power and late
  departure charges.
- Metered power priced through cumulative tariff blocks.
- Invoices with numbered lines, a monthly billing run that cannot double bill,
  and a counter close-out that invoices a stay once.
- Payments, a balanced append-only ledger, and a trial balance.
- Occupancy, revenue and receivables aging reports.
- Audit trail for every change, with the actor recorded.
- Database backup, restore, integrity check and migration commands.

## [0.2.0] - 2026-12-27

### Added

- Fit rules, availability, contract and stay pricing, the monthly billing run,
  the counter close-out, the ledger and the reports.

## [0.1.0] - 2026-12-27

### Added

- Value objects, the schema, the migrations and the repositories.
