# Command reference

Every command accepts `--json` and `--actor NAME`, before or after the command
name. `--db PATH` is accepted on the root command. Defaults come from
`SLIPHAVEN_DB` and `SLIPHAVEN_ACTOR`.

Exit statuses are the same everywhere: 0 answered, 1 answered negatively,
2 unusable input or environment. Identifiers printed by a command are the ids
later commands take.

## demo

`sliphaven demo seed` fills an empty database with a small marina to explore:
two docks, six berths, three owners with vessels, summer and winter tariffs, a
seasonal contract and a checked-in stay. The dates are taken from today, so the
contract is running and the stay is afloat whenever it is run. It exits 1 and
changes nothing when a marina already exists.

## marina backup

`sliphaven marina backup book.db` writes a consistent snapshot of the book with SQLite's own
`VACUUM INTO`, then opens the copy, runs its integrity check, reads the schema version and counts the
owners, vessels, contracts, stays, invoices and payments. It refuses to overwrite a file that is
already there, and makes the directory if it is missing.

## marina

| command | what it does |
| --- | --- |
| `marina setup --name NAME [--currency USD]` | create the marina record; a second one is refused |
| `marina show` | the marina and its settings |
| `marina set KEY VALUE` | set an integer setting such as `grace_days` or `late_departure_cents_per_day` |

## report fuel-trend

`sliphaven report fuel-trend --from DATE --to DATE` puts a month on each line: the litres sold, the
money taken, what they cost and what the litre made. A price rise shows up as a month where the litres
held and the margin did not, which is the argument for moving the pump price before the marina across
the road does.

## report fuel-stock

`sliphaven report fuel-stock` says what is in every tank: the litres, the capacity, what they are
worth at what they cost, the margin at the pump price, and which tanks are low enough to order a
delivery before the weekend. The figure the dock asks for on a Friday.

## report fuel-customers

`sliphaven report fuel-customers --from DATE --to DATE` says what each boat took off the dock, dearest
first, and how much of the pump's trade went on an account rather than over the counter. A pump whose
trade is mostly on accounts is a credit line as much as a fuel dock, and that share is the figure the
office argues about when an owner disputes a season's charges.

## report fuel-dips

`sliphaven report fuel-dips --from DATE --to DATE` puts the dipstick readings of a window beside each
other, tank by tank, with the litres each dip added to or took off the gauge and the net. A tank
dipped up more often than down is a gauge reading low, which flatters the stock and hides a loss
somewhere else; a tank dipped down every time is fuel going missing between the delivery and the
pump. Dips recorded before a tank kept the direction are left out rather than guessed at.

## report fuel-losses

`sliphaven report fuel-losses --from DATE --to DATE` lists what the dock lost in a window: fuel written
off with its reason, and every dip that found less than the gauge said, with what each was worth at
cost. Fuel on the ground and fuel the gauge never had are the same money, and a dock that never reads
this blames the supplier for a tank that leaks while the leak gets worse.

## report fuel-margin

`sliphaven report fuel-margin --from DATE --to DATE` says what each tank took and what it made in a
window, best margin first, with what the average litre made. That last figure is what decides the pump
price: a tank making pennies a litre is a tank being filled at last month's price, and the marina across
the road has already moved.

## report fuel-prices

`sliphaven report fuel-prices --from DATE --to DATE` lists every change to a tank's cost or pump price
in a window, oldest first, with the margin each change left. The supplier moves first and the pump
follows a week later, and that week is the margin gone: this is the trail of both, so the office can
say when diesel moved rather than remember it.

## report fuel-sales

`sliphaven report fuel-sales --from DATE --to DATE` is the pump's own profit and loss: the litres sold,
the money taken, what went out of the tank at cost, and how much of the trade was written against a
boat rather than paid at the pump. A sale on a berth holder's account is money owed rather than money
taken, and the count of them is on the report for that reason.

## fuel

| command | what it does |
| --- | --- |
| `fuel tank add --code CODE --grade GRADE --capacity N [--cost MONEY] [--price MONEY]` | put a tank on the dock with nothing in it yet |
| `fuel tank list` | every tank with what is in it, what it is worth and what the litre makes |
| `fuel price TANK (--cost MONEY | --price MONEY)` | move the cost or the pump price, which is the whole margin |
| `fuel deliver TANK --litres N [--cost MONEY] [--on DATE] [--note TEXT]` | put fuel in from the road tanker, at what it cost this time |
| `fuel sell TANK --litres N [--price MONEY] [--contract ID | --berth CODE] [--on DATE]` | sell fuel off the dock |
| `fuel dip TANK --litres N [--on DATE] [--note TEXT]` | write what the dipstick says and record the difference |
| `fuel loss TANK --litres N --reason TEXT [--on DATE]` | write off fuel that went on the ground |
| `fuel history TANK` | every movement on one tank, oldest first |

A marina pump makes its money on the difference between what the litre cost when the tank was filled
and what it is sold for, and both of those move without anybody writing them down. So the tank carries
both figures, and every movement carries the price it happened at: a delivery at what the supplier
charged that week, a sale at what the pump was showing.

A gauge that drifts is the difference between a tank that makes money and one that loses it, and the
only way to know which is to put a stick in it and write the figure down: `fuel dip` records the
difference the stick found, and `fuel loss` records fuel that went on the ground with the reason on
it. `fuel history` is the whole trail on one tank, which is what a supplier's query is answered from.

What the yard cannot do is sell fuel it has not got. A sale that would take the tank below empty is
refused rather than recorded as a minus, because a negative tank is a dip nobody has taken and a sale
somebody forgot to write down.

## dock

| command | what it does |
| --- | --- |
| `dock add --code CODE --name NAME` | add a dock; codes are unique per marina |
| `dock list` | every dock with its id |

## berth free

`sliphaven berth free --from DATE --to DATE [--class CLASS] [--loa 11.5 --beam 3.6
--draft 1.8] [--tide MM]` answers the question the office gets on the phone:
which berths have nothing booked over that window, and which of them fit the
boat. The fit verdict comes from the same rules check-in uses, so the answer
cannot promise a berth that would then be refused, and a berth that does not fit
is listed with the reason (`too_long`, `too_wide`, `too_deep`).

## report berth-condition
report berth-swaps

`sliphaven report berth-swaps --from 2026-12-01 --to 2027-01-01` lists every trade of berths in a
window: the day, both boats and both berths. A swap writes two moves in one transaction, and a trail
of two moves does not say they were one decision, so the swap records its own event with both
contracts on it and this reads those events back. It is how the office answers an owner asking why
their boat is not where they left it, without ringing the yard.

## report berth-history

`sliphaven report berth-history A2` lists every contract that has sat on one berth, oldest first,
with the owner, the boat, the dates, what it billed, what came in, what is still owed and the share
collected.

## berth remeasure

`sliphaven berth remeasure BERTH --length 14 --depth 3.2 [--class large]` writes the measurements a
berth really has after a survey, a rebuild or a silting season. The price the berth carries follows
its class, so the reclassification and the measurement go in together.

A change that would leave a boat already on the berth outside it is refused: the contract was signed
against a berth the vessel fitted, and shrinking one under a boat is a conversation with the owner
rather than an edit.

## berth hold

| command | what it does |
| --- | --- |
| `berth hold add BERTH --for NAME [--contact TEXT] [--days 7] [--on DATE]` | keep a berth for a prospect until the hold runs out |
| `berth hold extend HOLD --to DATE` | keep the berth a few more days because the survey moved |
| `berth hold list [--on DATE]` | every hold still standing, soonest to run out first |
| `berth hold release HOLD [--on DATE]` | give the berth back before the hold runs out |
| `berth hold show HOLD [--on DATE]` | one hold: who it is for, how to reach them and the days left |

A survey booked for Thursday, an owner deciding between two yards: the office says it will hold the
berth, and without something on the yard the next person takes it. A hold blocks allocation the way
a contract does, so `berth free` stops offering it, and it lapses on its own day, so a prospect who
goes quiet does not keep a berth all season. Holds run from one day to ninety.

## berth stay-swap

`sliphaven berth stay-swap STAY_A STAY_B [--tide MM] [--dry-run]` trades the berths of two stays: the
same trade as a season, for two boats that are in for the week. The same refusal applies, because two
moves in a row cannot do it: each boat would have to sit on the berth the other one still holds. Both
berths are valued against both boats first, then the pair is written together.

## berth inspect

`sliphaven berth inspect --by "M. Hassan" --on 2026-12-20 --finding "A1:urgent:the aft cleat is
loose" [--dock A] [--note TEXT]` records one walk round the pontoons and everything it found. A
finding is against a berth and carries a severity: a **note** somebody should read, a **watch** to fix
before the season, or **urgent** for a cleat that will pull out with a boat on it.

Recorded on a pad a walk is lost by Friday, and the cleat is still loose in August. A finding stands
until it is closed, `berth finding list` puts the worst first, and `berth finding close` either says
what was done or points at the work order that did it, because "we fixed it" with no job number is how
the same cleat gets fixed twice.

`berth inspection list --from DATE --to DATE [--by NAME] [--dock A]` is the walks themselves: who
went round, on which day, and how many findings each one left behind. `--by` answers "what did the
Saturday man find" and `--dock` narrows it to one pontoon, where a walk of the whole yard still
counts because it covered that dock too. `berth finding list [--berth A1] [--dock A] [--all]` is the standing
list, worst first, with the days each has been open; `--dock` narrows it to the berths on one
pontoon, which is what a contractor sent to that pontoon reads.

`berth inspect-sheet walk.csv --by "M. Hassan"` records a walk from the sheet somebody typed on the
pontoon: `berth`, `severity` and `summary` columns, one row per finding, the whole sheet in as one
walk or not at all. A walk of twenty findings keyed in one at a time is how nine of them end up on the
record. A sheet with berth lines and nothing written against them is a walk where every berth was
fine, and it is recorded as one: a walk that found nothing still counts as having looked.

`berth finding work FINDING [--contractor NAME] [--due DATE] [--estimate MONEY]` raises a work order
for a finding and links it, so the contractor reads the finding's own words and the berth it was found
on. The finding stays open until the job is done: a work order raised is not the same as a cleat fixed,
and closing it with `--work ORDER` is what says which job did it.

`berth finding reopen FINDING --note "loose again after the June fix" [--on DATE]` puts a closed
finding back on the standing list. The closure note stays where it is and the count of times back goes
up, because what the first fix claimed to do is worth reading next to the fact that it did not hold:
a cleat tightened twice is a cleat to replace, and `report berth-condition` counts the standing
findings that are back after a fix.

## berth inspection show

`sliphaven berth inspection show WALK` reads one walk in full: who went round, on which day, on which
dock, the note the office wrote, and every finding it raised with its id and whether it is still
standing. It is the record the office reads when a boat is damaged and somebody asks when the pontoon
was last looked at, and the one a contractor reads before quoting, because a job raised off the walk
carries the finding's own words.

## berth swap

`sliphaven berth swap CONTRACT_A CONTRACT_B [--tide MM] [--dry-run]` trades the berths of two
contracts in one move. Two moves in a row cannot do it: each boat would have to sit on the berth the
other still holds, so the first move is refused for the berth the second boat is on. Both berths are
valued against both boats first, then the pair is written in one transaction, so a marina never ends
up with two boats on one berth because the second check failed after the first move went in.

A boat that does not fit the berth it would take stops the whole trade and neither boat moves, and a
berth taken by a third contract over either period does the same. `--dry-run` prints the two moves
and writes nothing.

## berth

| command | what it does |
| --- | --- |
| `berth add --dock CODE --code CODE --class CLASS --length M --beam M --depth M [--power AMPS] [--water/--no-water]` | add a berth; `CLASS` is small, medium, large or superyacht |
| `berth list [--class CLASS] [--status STATUS]` | berths with their dimensions in metres |
| `berth status CODE STATUS --dock CODE` | take a berth out of service or return it |

### owner note amend

`sliphaven owner note amend NOTE "will settle the 12th"` rewrites what a note says. The account keeps
the note in place and the audit trail keeps the wording it had before.

### owner note remove

`sliphaven owner note remove NOTE` takes a note off the account. A note written against the wrong
owner, or written twice, goes; the audit trail still records that it was written and taken back.

### owner note find

`sliphaven owner note find shower` reads every note on file and answers with the owner beside each
line. "What did we promise about the shower block" is asked with no idea whose account it was on, and
a percent or an underscore in the search is a character rather than a wildcard.

### owner note pin

`sliphaven owner note pin NOTE` lifts a note to the top of the account without changing the day it was
written: do not take a cheque, the berth is sublet, the owner asked not to be rung on Fridays. Pinned
notes lead the account, the search and the handover sheet, so the warning is read before the mistake
rather than after it. `owner note unpin NOTE` puts one back where its date puts it.

## owner note

`sliphaven owner note add OWNER "promised to settle the May invoice on Friday"` keeps what the office
was told against the owner it was told about, and `owner note list OWNER` reads them back newest
first. A promise, a complaint, a change of address: the part of the account a balance cannot carry.

`owner note add OWNER "ring him back about the fender" --follow-up 2027-03-01` makes the note work as
well as a record: it comes back on `owner note due` on that day, with the account it belongs to, so
"ring him back in March" is a call somebody makes rather than a sentence nobody reads again.
`owner note due [--on DATE] [--within N] [--owner OWNER]` is the list of what the office said it would come back to,
oldest first, and `--within` brings the next few days in beside it, and `--owner` answers the other question: what does
the office owe this one account. `owner note done NOTE [--on DATE]`
marks it done on the day it was actually done; the note stays on the account, because what was
promised and when it was come back to are the same record. `owner show OWNER` carries the account's
open promises, so the counter sees what it owes before it picks up the phone.

## owner merge

`sliphaven owner merge OWN_DUP --into OWN_REAL [--dry-run] [--same-person]` folds a duplicate owner
record into the one that is really theirs. The duplicate's boats, contracts, stays and waiting
entries move onto the surviving record, and the duplicate stays on file pointing at it, because
invoices and the audit trail already name it.

Two records carrying different contact details are refused unless `--same-person` says outright that
they are one person: a shared name is not proof, and folding the wrong two owners together is worse
than the duplicate. `--dry-run` counts what would move and writes nothing.

## owner

| command | what it does |
| --- | --- |
| `owner add --name NAME [--email] [--phone] [--tax-id] [--address]` | add the billing party |
| `owner list` | owners with their ids |
| `owner contact OWNER_ID [--email] [--phone] [--address]` | replace contact details |

## vessel

| command | what it does |
| --- | --- |
| `vessel add --owner OWNER_ID --name NAME --registration REG --loa M --beam M --draft M --type TYPE` | add a vessel; `TYPE` is sail, motor, catamaran or workboat |
| `vessel list [--owner OWNER_ID] [--search TEXT]` | vessels, searchable by name or registration |
| `vessel measure VESSEL_ID --loa M --beam M --draft M` | correct the dimensions the fit rules use |

## plan

| command | what it does |
| --- | --- |
| `plan add --code CODE --class CLASS --season SEASON --unit UNIT --amount MONEY --effective-from DATE [--min-nights N] [--liveaboard MONEY] [--water MONEY] [--included-kwh N] [--tier BOUNDARY:CENTS ...]` | add a tariff; `UNIT` is night or month; a tier is `100:25` (100 kWh at 25 cents) or `open:40` |
| `plan list` | every plan with its class, season, unit and amount |

## contract

| command | what it does |
| --- | --- |
| `contract create --owner ID --vessel ID --berth ID --plan CODE --start DATE --end DATE [--deposit MONEY]` | draft a seasonal contract; the season comes from the start date |
| `contract activate CONTRACT_ID [--tide MM]` | activate it once the boat fits and the berth is free |
| `contract suspend CONTRACT_ID --start DATE --end DATE --reason TEXT` | stop billing for a window and mark the contract suspended |
| `contract resume CONTRACT_ID` | back to active |
| `contract extend CONTRACT_ID --end DATE` | move the end date |
| `contract terminate CONTRACT_ID` | end it for good |
| `contract renew CONTRACT_ID [--plan CODE] [--quote]` | draft next season's contract, or say what it would cost and what would stop it |
| `contract move CONTRACT_ID --berth CODE [--tide MM]` | move it to a berth that fits and is free |
| `contract list [--status STATUS]` | contracts |
| `contract show CONTRACT_ID` | one contract with its suspension windows |

## contract transfer

`sliphaven contract transfer CONTRACT --owner OWNER` records a boat changing
hands while it is in the water. The berth and the running contract stay as they
are and only the owner moves, so the new owner keeps the slot instead of
rejoining the waitlist. The vessel's owner moves with it, and both changes are
audited.

Refused when the contract is not active, when the named owner already holds it,
or when the seller still has an invoice outstanding on that contract: a debt does
not follow the boat. Settle the invoice, then transfer.

## contract suspend

`sliphaven contract suspend CONTRACT --start --end --reason` stops billing for a
window. The command also says what those days are worth at the contract's own
tariff: a suspension before the month is billed needs nothing, but one that lands
after the invoice was issued is what the credit note should be for.

## contract close

`sliphaven contract close CONTRACT --on DATE [--dry-run]` refuses while anything is owed, refunds
the deposit and ends the contract in one transaction. The answer says what the berth's account
came to: invoices, billed, settled, credited, written off and what is left owing. `--dry-run`
runs the same checks and reports the same figures without writing anything.

## contract close
`sliphaven contract close CONTRACT --on 2026-11-01` settles a contract in one
transaction: it refuses while an invoice on the contract is still unpaid, refunds
whatever deposit is held, and ends the contract. The berth is free from the next
day. Check `report unbilled` for the closing month first: days used before the
closing are still billed by `invoice run`, after the deposit has gone back.

Closing twice is refused rather than reported as a second refund of nothing.

## contract deposit forfeit

`sliphaven contract deposit forfeit CONTRACT --amount M --reason TEXT --on DATE` keeps part
of a deposit instead of giving it back: a broken cleat, a lost key, a bill nobody paid. The
liability falls and other revenue rises by the same amount, so the trial balance still adds
up, and the reason goes on the record because the owner is entitled to read it. More than
is held is refused, and so is a reason too short to mean anything.

## contract deposit restore

`sliphaven contract deposit restore CONTRACT --amount M --reason TEXT --on DATE` puts a kept
deposit back on the liability because the forfeit was wrong: revenue falls, the liability
rises, and the history reads forfeit then restored rather than a gap. It refuses more than
was actually kept after earlier restorations, and a reason is required.

## contract deposit transfer

`sliphaven contract deposit transfer FROM --to TO [--amount M] --reason TEXT` moves held deposit
from one contract to another when an owner changes berth inside the marina. The marina still holds
the money; only the contract changed, so recording it as a refund and a fresh deposit would move cash
twice through the bank and show the owner their money going out and coming back.

A transfer larger than the first contract holds, or one that would leave the second holding more
than its agreed deposit, is refused.

## contract deposit unapply

`sliphaven contract deposit unapply CONTRACT INV-0007 --amount 400.00 --on 2026-06-25 --reason
"wrong invoice"` puts applied deposit money back on the deposit and the invoice back to owing what it
owed. The office applies it to the wrong month, or to an invoice the owner was already paying by
transfer: the undo is one move, with the reason on the record beside both figures.

## contract deposit show

`sliphaven contract deposit show CONTRACT` lists every deposit movement on a contract, oldest
first, with the reason a forfeit gave and what is still held.

## contract deposit take|refund

`sliphaven contract deposit take CONTRACT --amount 500.00 --on 2026-05-01` records
a deposit received: cash in, a liability to the owner out, in one balanced
posting. `contract deposit refund` posts the reverse. The position is the sum of
the movements, so a partial refund leaves the rest held, and `report ledger`
shows what the marina owes under `customer_deposits`.

Refused: taking more than the deposit agreed on the contract, refunding more
than is held, and any non-positive amount. `contract terminate` is refused while
a deposit is still held, so the refund is part of closing the contract rather
than something an owner has to ask for later.

## store order

| command | what it does |
| --- | --- |
| `store supplier add --name NAME [--contact TEXT] [--account REF]` | put a supplier on the books |
| `store supplier list` | every supplier on the books |
| `store order add --supplier NAME --item ITEM:QTY[:COST] [--item ...] [--on DATE] [--note TEXT]` | place an order with the price agreed on each line |
| `store order from-low --supplier NAME [--on DATE]` | place one order for everything the reorder list says to buy |
| `store order list [--open-only]` | the orders still open, or everything placed in the last year |
| `store order show ORDER` | one order with its lines and where it has got to |
| `store order receive ORDER [--on DATE] [--note TEXT] [--line ITEM:QTY ...]` | put the delivery on the shelf at the price the order agreed, whole or in part |
| `store order line ORDER --item ITEM --quantity N [--cost MONEY]` | add a line to an order still coming |
| `store order drop-line ORDER LINE` | take a line off an order the supplier cannot fill |
| `store order cancel ORDER [--on DATE]` | call an order off before the delivery comes |

The reorder list says what to buy; the order is what was actually asked for, from whom, at what price.
Without it the yard orders the same fenders twice, or waits a fortnight for a shackle nobody wrote
down, and the shelf is still empty when the contractor arrives. `store order from-low` places the whole
reorder list as it stands, which is the Friday list arriving as a Monday order without anybody keying
it in again.

A delivery lands at the price the order agreed rather than at whatever the catalogue says this week,
because the shelf has to be worth what was actually paid for it. An order that is cancelled never
arrives: receiving it is refused, so the shelf cannot gain stock nobody bought.

`store order line ORDER --item SHA-08 --quantity 4` puts another line on an order the supplier has not
delivered yet, at the price agreed or at what the shelf says the line costs: the chandlery says it can
get the shackles after all, and adding the line to the order it belongs to keeps the delivery, the
price and the outstanding count on one record instead of a second order nobody links to. `store order
drop-line ORDER LINE` takes a line off when the supplier cannot fill it, while the rest is still
coming; a line part of which has arrived cannot come off, because the shelf is holding it.

## store issue-sheet

`sliphaven store issue-sheet list.csv [--on DATE] [--dry-run]` issues a contractor's list in one
sitting. The sheet needs `code` and `quantity` columns, and a `contract` or `berth` on every line,
because stock that went onto a boat with nothing to charge it to is stock the yard gave away.

The whole sheet goes in one transaction: a line that cannot be issued stops the run and names the
line, and nothing is half-issued. `--dry-run` prices the sheet without moving the shelf.

## store item level

`sliphaven store item level FEN-30 --at 4` sets the level a line is bought again at. It is the point
the shelf should never quietly fall below: two fenders for a boat the yard knows, a box of shackles
for a season. Left at one the line is bought a piece at a time and the boat waits a week for a fender;
set too high it is money standing on a shelf. `report store-cover` is what says which way a level is
wrong.

## store item substitute

`sliphaven store item substitute add FEN-30 --with FEN-40 [--note "the bigger one is fine on the
pontoons"]` says that one line stands in for another, and `store item substitute list FEN-30` reads
the list back with what is actually on the shelf, because a substitute nobody has in stock is not a
substitute. `store item substitute remove FEN-30 --with FEN-40` takes it off when the yard stops
handing that one over.

When the shelf runs out of 30cm fenders the yard hands out 40cm ones and says so on the bill; what
nobody writes down is which line stands in for which, so the person at the counter either knows it or
rings somebody who does. A substitute is not a replacement, because both stay on the shelf, and the
note is where the yard says whether the swap is fine in one direction only. `report store-low` carries
the substitutes that are in stock beside the line it is out of, and `store issue` that comes up short
names what would stand in, which is the moment both are used.

## store item retire

`sliphaven store item retire FEN-30 --reason "supplier stopped making them" [--with FEN-40]` stops
stocking a line.
Deleting it would take its movements with it, and those movements are why last season's bill says what
it says, so the line is retired instead: off the shelf and off the shopping list, still readable
through `store history` and `store item list --retired`. A line with stock still on it is refused,
because retiring it would lose the count. `--with` records the line that replaces it as its
substitute in the same step, because a line retired without one is a line the counter keeps asking
about for a season.

## store

| command | what it does |
| --- | --- |
| `store item add --code CODE --name NAME [--unit each] [--reorder-at N] [--cost MONEY]` | put a line on the shelf with nothing in stock yet |
| `store item list [--low]` | every line, or only the ones at or below their reorder level |
| `store receive ITEM --quantity N [--cost MONEY] [--on DATE] [--note TEXT]` | put stock on the shelf, at a new price when the supplier moved |
| `store issue ITEM --quantity N (--contract ID | --berth CODE) [--on DATE] [--note TEXT]` | take stock off the shelf for a boat |
| `store issue-sheet PATH [--on DATE] [--dry-run]` | issue a contractor's list in one sitting, or none of it |
| `store write-off ITEM --quantity N --reason TEXT [--on DATE]` | take damaged stock off, with the reason on the movement |
| `store count ITEM --counted N [--on DATE] [--note TEXT]` | write what the shelf really holds, and record the difference |
| `store history ITEM` | every movement on one line, oldest first |

The yard buys fenders by the dozen and uses them one at a time, and without a count on the shelf
nobody knows there is no life ring until somebody needs one. Every change is a movement with a
reason on it, so a count that does not match is answered by the movements rather than by an argument.

Issuing refuses to go below zero: a shelf that says minus two fenders is a count nobody has done, not
a stock figure. `--reorder-at` is the level the line has to be bought again at, and `store item list
--low` is the shopping list before the weekend.

## stay quote

`sliphaven stay quote --berth BERTH --plan CODE --arrival DATE --departure DATE
[--liveaboard]` prices a stay before it is booked: the berth nights at the plan's
rate, the liveaboard surcharge and water when the plan carries them, and the
total. Nothing is written, so the counter can answer "how much for four nights?"
without creating a booking.

## stay

| command | what it does |
| --- | --- |
| `stay create --owner ID --vessel ID --berth ID --plan CODE --arrival DATE --departure DATE [--liveaboard]` | book a transient stay |
| `stay checkin STAY_ID [--tide MM]` | check it in once the berth is free and the boat fits |
| `stay checkout STAY_ID --on DATE` | record the departure and invoice the stay |
| `stay extend STAY_ID --departure DATE [--dry-run]` | keep a boat longer: refuses if the berth is taken for the extra nights, prices them at the booked plan, `--dry-run` quotes only |
| `stay move STAY_ID --berth CODE [--tide MM]` | move it to a berth that fits and is free |
| `stay cancel STAY_ID` | cancel a stay that has not been checked in |
| `stay list [--status STATUS]` | stays |

## waitlist

| command | what it does |
| --- | --- |
| `waitlist add --vessel ID --owner ID --class CLASS --from DATE [--min-length MM] [--priority N]` | join the list |
| `waitlist list [--class CLASS]` | waiting entries, highest priority first, then longest wait |
| `waitlist promote --berth ID --from DATE --to DATE [--tide MM] [--dry-run]` | rank the list against a freed berth and offer it to the best fit |
| `waitlist offer ENTRY_ID` / `place` / `withdraw` | move an entry through its states |

## waitlist expire

`sliphaven waitlist expire [--days 7]` returns offers nobody answered to the
waiting list, so the next candidate can be offered the berth. An offer records
the day it was made; the default window is seven days. A window shorter than a
day is refused.

## closure

| command | what it does |
| --- | --- |
| `closure add (--berth ID | --dock ID) --start DATE --end DATE --reason TEXT` | close one berth or a whole dock |
| `closure list` | closures |
| `closure extend CLOSURE (--to DATE \| --days N)` | push a closure's last day out because the work overran |
| `closure impact (--berth ID | --dock ID) --start DATE --end DATE` | which contracts and stays a proposed closure would disturb |
| `closure remove CLOSURE_ID` | remove one recorded by mistake |

## meter

| command | what it does |
| --- | --- |
| `meter record --berth ID (--contract ID | --stay ID | --vacant) --on DATE --kwh N [--opening N]` | record the dial in kWh |
| `meter history READING` | everything the office did to one reading: who read it, who changed it, and what the change moved |
| `meter correct READING --kwh N --reason TEXT [--on DATE] [--rebill] [--accept-legacy]` | write the right figure on a reading that was keyed wrong, keeping what it said before, and move the invoice when asked |
| `water correct READING --litres N --reason TEXT [--on DATE] [--rebill] [--accept-legacy]` | write the right figure on a water reading that was keyed wrong, and move the bill when asked |
| `water history READING` | everything the office did to one water reading |
| `water list [--contract ID | --stay ID]` | water readings for one agreement |
| `meter swap BERTH --old-serial S --new-serial S --closing N [--opening N] [--on DATE] [--reason TEXT]` | change the meter on a berth and close the old one's reading |
| `meter swaps BERTH` | every meter change on one berth, oldest first |
| `meter list [--contract ID | --stay ID | --berth CODE]` | readings for one agreement, or one berth across its agreements |

### Reading the dial

Read on the last day of each month and at handovers. The previous dial on the berth
is the starting point, even across contracts and stays. The first reading without a
known start counts from zero and says so. Supply `--opening N` with the first
reading for a boat to state its arrival figure. A month with no reading bills
zero metered units. The entire difference belongs to the next reading's month.

For example, with a zero start, these dials give 200 kWh in May and 90 in June.

```bash
sliphaven meter record --berth A1 --contract ID --on 2026-05-07 --kwh 50 --opening 0
sliphaven meter record --berth A1 --contract ID --on 2026-05-14 --kwh 100
sliphaven meter record --berth A1 --contract ID --on 2026-05-31 --kwh 200
sliphaven invoice run --month 2026-05
sliphaven meter record --berth A1 --contract ID --on 2026-06-30 --kwh 290
sliphaven invoice run --month 2026-06
```

On an empty berth use `meter record --berth A1 --vacant --on DATE --kwh N`
or `water record --berth A1 --vacant --on DATE --litres N`. When the next boat
arrives, give its opening dial if it differs from the last figure. The intervening
units go to nobody. The single-month `report leakage`, `report power` and
`report water` show the relevant units separately as
`vacant_kwh_milli` and `vacant_litres`. Without readings at the boundaries
the office cannot distinguish unoccupied use. The lists show each interval.
In JSON, `consumed_milli` and `consumed_litres` include an assumed zero start.
The older `total_used_*` fields cover only intervals with a known previous dial.

`report power-trend`, `report water-trend`, `report power-allowance` and
`report power-spikes` use differences. `report unread` and `report meter-gap`
check the boat's own readings. A late reading that would change the following
billed interval is refused, including on import.

## meter swap

`sliphaven meter swap A1 --old-serial M1 --new-serial M2 --closing 412 --opening 0
--on 2026-07-15` closes one dial and starts the other. Starting from zero, a
reading of 400, a closing dial of 412, and a new dial of 30 give 400 + 12 + 30 =
442 kWh. The same reset applies on a vacant berth. `meter swaps A1` shows the
serial history. Swap figures are fixed. The new dial is read after the swap day.

## meter history

`sliphaven meter history mtr_01H...` prints the trail behind one reading: who recorded it, who
changed the figure and what the change moved. A bill questioned in the autumn is answered by that
trail rather than by anybody's memory.

## meter correct

`sliphaven meter correct mtr_01H... --kwh 34 --reason "a digit was keyed out"` puts the figure the
meter actually showed on a reading that was keyed wrong. The row keeps its day and its agreement, so
the interval it covers does not move; what it said before and why it changed stay beside it, and the
list prints a note on the row, including what the bill moved by when `--rebill` was used.

Use `--rebill` on an issued invoice, including one paid in full. The office prices the entire
interval again using the original blocks and included units, then subtracts the utility amount
already billed, including earlier corrections. The difference posts on the correction day
(`--on`, today by default). At 25 cents for the first 100 kWh and 30 cents above that,
150 to 180 adds 9.00. Going from 180 to 120 next credits 18.00. Each change stays in
`meter history READING` and `report meter-corrections`, even when it moves no money.
For an open dispute, use `invoice resolve INVOICE --note TEXT` first. Follow any
write-off reversal instructions before retrying. No refund or void is needed to correct a bill.

Correcting the last reading in May also changes the first interval in June.
If both were billed, the output lists both invoice numbers and differences
(`adjustments` in JSON, in cents). At 20 cents through 50 kWh, 35 through 150
and 60 above, correcting 200 to 210 adds 6.00 to May and credits 3.50 to June.
Both post on the correction day. `report account` shows each movement once.
`report manual-charges` excludes automatic corrections. If the next period has
yet to be billed, the corrected difference is used when the first bill goes out.
`meter history` and `water history` retain the invoice differences with the change.

Upgrade 50 keeps the old amounts and reported units. If the old sum differs
from the dial calculation, inspect `invoice show NUMBER` for each affected bill.
Only after review repeat `meter correct` or `water correct` with
`--rebill --accept-legacy`. This also reconciles the earlier counting error.

A correction also has to keep the meter counting up, so it cannot go below the reading before it or
above the one after.

## water history

`sliphaven water history wtr_01H...` prints the trail behind one water reading: who recorded it, who
changed the figure and what the change moved.

## water correct

`sliphaven water correct wtr_01H... --litres 600 --reason "a digit was keyed out"` puts the figure
the meter actually showed on a water reading that was keyed wrong. The rules are the same as
`meter correct`: the row keeps its day and its agreement, what it said before and why it changed stay
beside it, the figure has to keep the meter counting up, and a month that is already billed is
refused unless `--rebill` is passed. The original water tariff applies to all the litres together.
Rounding happens once before subtracting what was billed. Repeat corrections and paid invoices
work as for power. Use `water history READING` or `report water-corrections --month YYYY-MM`.

## Money dates

Use the actual business day. Reports for a month include its first day and stop before the
first day of the next month.
`report account`, `report contract-account` and `payment book` include the last day supplied
to `--to`. On a past day, `report season-close`, `report departures`,
`report renewals`, `report season-turn`, `report deposit-return` and `report deposits`
use contract ends known at the cutoff where a date is supplied. The same end history
applies to churn, closure impact, unread, meter-gap and unbilled reports.

An original monthly contract run belongs to its service month. Its posting day is
the issue day inside that month, otherwise the first service day. A stay posts when issued.
A replacement, correction, credit, refund, reversal or recovery belongs to its own day.
Use `invoice list --month YYYY-MM` or `export invoices --month YYYY-MM --out PATH` for the
register at the end of the month. Use `invoice show NUMBER` for the live balance. Unissued
drafts stay out of the register unless explicitly requested with `invoice list --status draft`.
`export ledger` writes the posting day and retains the original creation time in storage.
A genuinely earlier receipt can be entered later with its actual `payment record --on` date,
from the day the bill was issued. Nothing against a bill can be dated before that day.
`export payments` keeps the owner billed even after the contract changes hands.
`dock show --on DATE` uses occupancy on that day. `report reminders --on DATE` uses the
balance, dispute and reminders known through that date. `report fee-accrual --on DATE`
checks whether a dispute was open on that day. Fuel and store date ranges use the
day of each movement. Deposit balances include only movements through the requested day.

The following commands refuse a future day for a completed transaction.

- `invoice run` for a future month, `invoice charge`, `invoice charges`, `invoice charge-reverse`,
  `invoice charge-fuel`, `invoice charge-store`, `invoice charge-sublet`, `invoice credit`,
  `invoice dispute`, `invoice resolve`, `invoice write-off`, `invoice write-off-stale`,
  `invoice late-fee` and `invoice waive-fee`.
- `payment record`, `payment allocate`, `payment reverse`, `payment reverse-batch`, `payment refund`,
  `payment import`, `import payments` and the agreement, revision and cancellation days of a
  `payment plan`. Instalment due dates can be in the future.
- `contract close`, `contract deposit take`, `refund`, `forfeit`, `restore`, `apply`, `unapply`
  and `transfer`, and `stay checkout`. A future `invoice run` or `contract close` can be previewed
  with `--dry-run`.
- `meter record`, `meter swap`, `meter correct`, `water record`, `water correct`, `import meters`
  and `import water`. A new reading inside an already billed interval is refused. Correct
  the existing reading with `--rebill` or record a separately priced missing charge with
  `invoice charge`.
- `fuel deliver`, `fuel sell`, `fuel loss`, `fuel dip`, `store count`, `store issue`,
  `store issue-sheet`, `store receive`, `store write-off`, `store item merge`, `store item retire`,
  `store order receive`, `work done`, `work step done` and `work bill`.

Upgrade 49 runs when the database opens. It uses dated records and the audit trail to recover
posting dates. Check standard error for an **Unknown day** warning. It names the affected
record. Dated reports exclude that movement until its day can be established.

## invoice

| command | what it does |
| --- | --- |
| `invoice run --month YYYY-MM [--dry-run]` | bill contracts in force in the month, including those terminated since, once each |
| `invoice list [--status STATUS] [--month YYYY-MM]` | invoices with their balances |
| `invoice show INVOICE_ID` | one invoice with its lines, its reminders, its credit notes and its late fees |
| `invoice issue INVOICE_ID` | issue a draft |
| `invoice void INVOICE_ID --reason TEXT` | void an invoice with no remaining payment or credit |
| `invoice credit --invoice ID --amount MONEY --reason TEXT --on DATE` | issue a credit note against an invoice that has already taken money |
| `invoice write-off-stale --older-than N --reason TEXT [--on DATE] [--dry-run]` | write off the whole book's debt older than N days, in one pass |
| `invoice charge --invoice ID --kind K --description TEXT --amount M [--on DATE]` | put a charge the tariff does not cover on an invoice that has gone out |
| `invoice dispute ID --reason TEXT [--on DATE]` | stop the late fee and the reminders on an invoice the owner is querying |
| `invoice resolve ID` | lift a dispute; the invoice is an ordinary debt again |
| `invoice late-fee [ID] [--all-overdue] [--on DATE] [--rate-bps N] [--grace-days N] [--stop-after-days N] [--dry-run]` | charge a late fee on one overdue invoice, or on every overdue invoice in one sweep |

`report arrears` and `report overdue` both answer for a day when you give them
`--as-of`, and for now when you do not: only the payments, credits and write-offs
recorded up to that day count, and the late fee they quote deducts only the fees
charged by that day. `report aging --as-of` is the report that buckets a past
date, because it reads the settlements recorded up to that day.

Voiding keeps the invoice on file and takes its postings back out of the ledger,
and the month it covered can be billed again: `invoice run --month` looks for a
live invoice for that period, so a void one no longer blocks the replacement. A
credit note reverses the revenue the invoice actually charged, in proportion to
what each kind of charge came to, so crediting a berth charge does not leave
berth revenue overstated.

## payment

| command | what it does |
| --- | --- |
| `payment record --invoice ID --amount MONEY --method TEXT --on DATE [--reference TEXT] [--again]` | settle part or all of an issued invoice |
| `payment list --invoice ID` | payments on one invoice |
| `payment reverse PAYMENT --reason TEXT [--on DATE]` | take a payment back: a bounced cheque, a chargeback, a figure keyed twice |
| `payment reverse-batch --reference TEXT --reason TEXT [--on DATE]` | take back every payment on one bank reference, as a returned deposit slip |

## remind

| command | what it does |
| --- | --- |
| `remind invoice INVOICE --channel CHANNEL --on DATE [--note TEXT]` | record that the office wrote to an owner about an unpaid invoice |
| `report reminders [--days N] [--on DATE]` | invoices that still owe money and have not been written about lately |

A reminder is a record of a conversation, not a money movement: it does not change
what the invoice owes. The channel is one of `email`, `post`, `phone` or
`in_person`, and a reminder cannot be dated after today.

## export reversals

`sliphaven export reversals --month 2026-05 --out reversals.csv` writes the payments taken back that
month, with the day the money arrived, the day it went back, the invoice, the owner and the reason.

## export water-corrections

`sliphaven export water-corrections --month 2026-12 --out water.csv` writes the corrected water
readings of a month with both figures, both days and what the bill moved by.

## export stays

`sliphaven export stays --out stays.csv` writes the transient book: arrival, departure, nights, boat,
owner, berth, status and whether the guest lived aboard. It is what the office reads back when a guest
asks what they were charged for, and what the yard counts for the visitor share of the season.

## export statement

`sliphaven export statement --owner OWNER --from --to --out` writes one owner's
charges and payments from `--from` up to but excluding `--to`. It uses the descriptions
from the account, with a running balance and the deposit movements
on their contracts: a `deposit` column carries what was received and refunded,
and the summary line reports what is still held at the end of the window,
what came in before it included. The running balance stays a
receivables figure; a deposit is a liability and is reported separately rather
than netted into it.

## vessel transfer

`sliphaven vessel transfer VESSEL --to OWNER [--on DATE] [--reason TEXT]` moves a boat to another
owner when it changes hands. The vessel record moves; the contracts it ran and the invoices it was
billed stay with the owner who signed for them, because moving those would rewrite who owed what.

A boat with an agreement still running is refused: the berth is contracted to the old owner and the
next bill would go to somebody who never signed for it. Terminate or transfer the contract first.

## import tariffs

`sliphaven import tariffs --file prices.csv [--dry-run]` reads a sheet of `code,amount,effective_from`
rows and writes one rate plan revision per row, which is how next season's prices reach the book
without anybody retyping them. A row naming a plan that is not on file is refused rather than
created: a new tariff is a decision about the season, and a typo in a code should not quietly become
a price.

## report account

`sliphaven report account OWNER --from DATE --to DATE` prints one owner's account: every
invoice issued, payment received, refund handed back, credit note, late fee and deposit
movement in the window, with a running balance, the balance brought forward and the deposit
still held. Late fees are named inside the bill they were charged on, with the days late, the
rate and the money, without counting them twice, and a charge typed on or a fee waived shows as a
note on the day it happened without moving the balance.

## report contract-account

`sliphaven report contract-account CONTRACT --from DATE --to DATE` prints one berth's account:
the invoices raised on that contract, what was paid against them, the deposit movements for
it, the balance brought forward and the balance left. Nothing from the owner's other berths
appears, so an office closing a contract reads one berth at a time.

## report revenue-docks

`sliphaven report revenue-docks --month 2026-05` shows what each dock's berths earned, kind by
kind, largest first. A pontoon that earns the least and costs the most is a decision about the
tariff rather than about an owner.

## report revenue

`sliphaven report revenue --month 2026-12 --months 6` shows what the window earned month by
month, split by the kind of charge behind it, with a total column. It answers which part of the
tariff earned the season, so power falling while berthing holds shows as two columns.

## report aged-trend

`sliphaven report aged-trend --months 6` shows how old the marina's debt was at the end of each
month: the 30/60/90 buckets and the total owed, each aged as of its own month end. It is the
answer to whether the arrears are getting older.

## report aged-docks

`sliphaven report aged-docks --month 2026-12` ages each dock's debt at the end of a window: the
30/60/90 buckets per pontoon, the total owed and the marina's total in the footer. A pontoon
with a season of arrears is a conversation about that pontoon.

## report aged

`sliphaven report aged --month 2026-12` ages what every owner owes at the end of a window:
one row per owner with the 30/60/90 buckets, the total owed and the oldest bucket still
holding money, plus the totals in the footer. The original charge keeps its age. Later increases age separately.
The fee calculation rounds the combined daily amounts once and excludes late fees from principal.

## report owner-trend

`sliphaven report owner-trend OWNER --months 6` shows one owner's balance at the end of each month:
brought forward, charged, settled, owed and what is held on deposit. It is the owner's own answer to
whether their account is getting better, read with the same arithmetic as the marina's sheet.

## report accounts

`sliphaven report accounts --month 2026-05` gives every owner a row for the window: brought
forward, charged, settled, written off, owed, and what is held on deposit, largest balance
first, with the total owed in the footer. The closing column for one owner matches
`report account` for the same window.

## report reversal-owners

`sliphaven report reversal-owners --month 2026-05` lists the owners whose payments came back, with
how many, how much, what they paid in the same window and the share that came back. One bounced
cheque is an accident; a share that stays high is how an owner pays.

## report reversal-trend

`sliphaven report reversal-trend --months 6` puts the money taken back each month beside what was
banked that month and the share it comes to, because one bounced cheque is an event and a climbing
share is how the desk takes money.

## report reversals

`sliphaven report reversals --month 2026-05` lists the payments taken back in the period with the
invoice, the owner, the method, how long the money sat on the books and the reason, and how much is
owed again at the close of the reversal day.

## report renewal-value

`sliphaven report renewal-value --days 120` prices every contract that ends inside the window at
next season's tariff and sets it against what the berth billed this season. A contract that cannot
be renewed stays in the list with its reasons, so the difference column is never flattered by
dropping a berth.

## report renewals

`sliphaven report renewals --days 60` lists the contracts ending inside the window with what is
held for each, what it still owes, what it billed last season and whether a renewal is drafted,
and the footer says what the whole list is worth.


`sliphaven report renewals [--days 60]` lists the running contracts that end
inside the window, soonest first: the owner, the berth, the day it ends, the
deposit still held, what is owed, and whether a renewal has been drafted for the
same vessel. The rows without one are the ones to chase before the season turns.

## report no-shows

`sliphaven report no-shows --month 2026-05` lists the bookings that never arrived, with the day the
boat was due, the nights the berth was held, the nights nobody slept in, the first-night charge and
the invoice. A booking that was cancelled is not in the list: only a booking that was marked missed
is written to the record the report reads.

## report moorage-mix

`sliphaven report moorage-mix --months 6` splits each month's billing into what came from seasonal
contracts and what came from boats passing through, with the transient share. A marina that lives on
transients fills in the summer; one that lives on contracts does the opposite.

## report occupancy-trend

`sliphaven report occupancy-trend --months 6` repeats occupancy month by month: berth-days sold
against the berth-days the marina had, and the utilisation that comes out of them.

## report open-steps

`sliphaven report open-steps` lists the dockside jobs with a step nobody has ticked, longest-standing
first, with the first step still to do. A pontoon job is worked through in somebody's head, the office
hears "done" and closes it, and the painting is discovered in the spring by the owner rather than in
the week by the yard. A step ticked off the next morning is a yard that is working; a job whose steps
have been open for a month is a job somebody thinks is finished.

## report owner-notes

`sliphaven report owner-notes --days 14` gathers what the office wrote against any owner in the
window, newest first, with the account beside each line. One note is for whoever opens that account
next; read together they are the week's briefing.

## report overdue

`sliphaven report overdue [--as-of DATE] [--grace-days N] [--late-fee-bps N]` lists
the invoices
that are past the day they were due, the latest debt first, with the owner, the
due date, how many days late and what is still owed. An invoice is due the
marina's `grace_days` setting after it was issued; `--grace-days` overrides it for
one run. A settled invoice drops off the list.

`--as-of` reads the list as it stood on that day: an invoice issued later is not on
it, and a payment recorded later does not settle it.

`--late-fee-bps` adds the fee each invoice has earned by that day at that annual rate,
worked out by the same rule `invoice late-fee` charges with. It charges nothing:
the figure is what the office would charge if it charged now. The marina's
`late_fee_bps` setting supplies the rate when the option is left out.

## report hold-outcomes

`sliphaven report hold-outcomes --from DATE --to DATE` says what became of the holds that ended in a
window: which were let go before their day, which ran out, and which turned into a booking. A booking
is a stay or a contract that started on the same berth inside the week after the hold ended, which is
the shape a converted hold actually takes: the survey on Thursday, the boat in on Saturday. The rate
is the share that converted, which is the number that says whether the yard's promises are worth the
berths they take off the market.

## report holds

`sliphaven report holds` lists the berths promised to somebody who has not signed, with what the days
on each would have earned at the class's own monthly tariff turned into a day. A hold costs money: the
berth cannot be let while it is held. The holds running out inside the week are marked, because those
are the phone calls.

## report gaps

`sliphaven report gaps --month 2026-05` shows the days each berth stood empty inside the window, how
many separate holes that was, the share of the open days a boat was on it, and what the empty days
would have earned at the class's monthly tariff prorated to a day. `--empty-only` leaves out the
berths that were full.

## report leakage

`sliphaven report leakage --month 2026-06` adds up the four ways a bill shrinks without anybody paying
it: late fees given back, credit notes, write-offs and reversed payments. Each has its own report and
nobody adds them up, so this puts the total against what the month billed and says which of the four
took the most. `--months 6` reads the same figure month by month.

## report late-fees

`sliphaven report late-fees --month 2026-06` lists the fees charged in a period with the days
late, the rate, the money and any waiver against each one. The footer separates what was
charged from what the marina actually kept.

## invoice waive-fee

`sliphaven invoice waive-fee --invoice ID --amount M --reason TEXT [--on DATE]` waives part of
the late fees charged on an invoice. The waiver is written on the fee row, so the next sweep
cannot charge the same money again, and it is paid for with a credit note, so the invoice owes
less and the revenue reverses. More than the fees still standing is refused.

## report water-corrections

`sliphaven report water-corrections --month 2026-12` lists the water readings corrected in the
period with both figures, the berth, the reason and what the correction moved on a bill that had
already gone out. It is the power report over the other meter, and the figures are in litres.

## report water-trend

`sliphaven report water-trend --months 6` repeats the water report month by month: litres read,
litres charged, litres nobody billed and what the water earned.

## report unbilled-work

`sliphaven report unbilled-work` lists the finished jobs whose cost never reached an invoice, oldest
first, with what each is worth, the contractor and what is at stake in total. The money leaves the
marina when the contractor is paid, and a job nobody billed is the quietest loss in the book: no
invoice, no reminder and no arrears list.

## report watchlist

`sliphaven report watchlist [--on DATE]` lists every owner with money outstanding, oldest debt first,
with the age band, how many bills are open, whether a payment plan is in place and whether anything is
being disputed. An owner three months behind and silent is a different decision from one three months
behind with a plan and a dispute open, and the list says which is which.

## report vacancy

`sliphaven report vacancy --days 30` shows the berths that are free today and the ones that come free
inside the window, with who is leaving, how many days they stand free and what filling them is worth
at the berth-day rate. `--daily-rate 40.00` prices it at another rate.

## report waitlist-funnel

`sliphaven report waitlist-funnel --month 2026-05` counts what became of the waiting list in the
period: entries offered, placed and withdrawn, how many are still waiting and for which class, and
the share of the settled entries that became a berth.

## report work-margin

`sliphaven report work-margin --month 2026-12` lists the jobs billed in the period with what each
cost, what the owner was charged and what the marina kept, and the same split per contractor. The
margin is the only place the marina's own labour shows: a season billed at cost says the yard is run
as a favour.

## report work-variance

`sliphaven report work-variance --month 2026-12` puts what each finished job was quoted at beside
what it cost, with the difference, the share it came to and which contractor's jobs ran over. A
season running over says the quotes are guesses rather than prices.

## report write-off-trend

`sliphaven report write-off-trend --months 6` shows the bad debt given up each month and what was
still given up at each month end.

## invoice write-off-stale

`sliphaven invoice write-off-stale --older-than 365 --reason "carried a year, never paid"`
makes one decision instead of one per invoice: everything issued more than that many
days ago and still owing is written off in a single pass, each with the reason on it.
Money owed for a year is not arriving next month, and carrying it as a receivable
makes every report about the marina a little less true.

An invoice under dispute is left alone and named in the output, because that one is a
question rather than a debt. `--dry-run` shows the invoices and the total and writes
nothing. A sweep that finds nothing old enough is refused rather than reported as a
quiet success, so a mistyped age cannot look like a clean book.

## invoice charges

`sliphaven invoice charges --from-file charges.csv [--dry-run]` applies a sheet of charges to a
month of invoices in one go. The sheet has four columns: `invoice`, `kind`, `description`, `amount`.
Every row is checked before anything is written, so a row naming an invoice the marina does not have
refuses the whole file rather than leaving half of it applied. `--dry-run` says what it would charge
and writes nothing.

## invoice charge-fuel

`sliphaven invoice charge-fuel INV-2026-0001 D1 --litres 80 [--price MONEY]` sells fuel to a boat and
puts what it took on the invoice that boat is billed on, in one move. A sale on a berth holder's
account is money owed rather than money in the drawer, so the two halves go together: fuel out of the
tank with nothing on the bill is a tank that will not add up at the next dip, and when the tank has not
got it, the invoice is left exactly as it was.

## invoice charge-reverse

`sliphaven invoice charge-reverse --invoice ID --amount M --reason TEXT --on DATE` takes a charge
back off an invoice that has already gone out: a credit note for the money with the reason on it,
so the invoice owes less and the revenue reverses. Nothing is deleted, because the bill the owner
was sent said it. On this invoice, date any new manual charge on or after the reversal.
For example, after a reversal on 11 December use `invoice charge --invoice ID --kind water
--description "Metered water" --amount 10.00 --on 2026-12-11`. Separate purchases on one day
can still be entered separately.

## invoice charge-sublet

`sliphaven invoice charge-sublet INV-2026-0001 sbl_01H...` puts the yard's share of a sublet on the
holder's invoice. The share is the marina's money, and leaving it on the record is how it never gets
billed: the guest has paid the holder, the holder has gone quiet, and the season closes with a figure
nobody collected. A cancelled sublet earned nothing and is refused, and so is an invoice that does not
bill the contract the berth was lent on.

## invoice charge-store

`sliphaven invoice charge-store INV-2026-0001 FEN-30 --quantity 2 [--note TEXT]` takes stock off the
shelf and puts what it is worth on the invoice in one move. A charge on a bill for a fender still on
the shelf is stock the yard has been paid for and still owns, and a fender off the shelf with no
charge on it is money the office has given away, so the two halves cannot be separated: when the
shelf does not have it, the invoice is left exactly as it was.

## invoice charge

`sliphaven invoice charge --invoice INV-2026-0001 --kind adjustment --description "broken cleat
replaced" --amount 85.00` puts money on a bill that has already gone out: a broken cleat, a
lost key, a night in a berth the boat was not booked into. The line carries the description,
the invoice total rises, and the ledger posts the same amount to the revenue account for that
kind, so a report can say what the marina actually earned rather than what the tariff
expected.

The kinds an office may add by hand are berth, power, water, liveaboard, late departure and
adjustment. A late fee has its own command and its own arithmetic, and a discount reduces
rather than charges. A disputed invoice refuses the charge: the argument is about the bill,
and adding to it mid-argument is not a reply.

## report dispute-trend

`sliphaven report dispute-trend --months 6` shows queries raised and answered each month and the
money still waiting at each month end, which is how the office sees queries piling up.

## report dispute-owners

`sliphaven report dispute-owners --month 2026-12` shows who queries, how many, how much of their
money is waiting and how long their queries stand on average.

## report documents

`sliphaven report documents --days 60` lists the insurance and survey papers that have lapsed or
lapse inside the window, worst first, with the boat and the owner to call. Boats with no insurance
paper on file at all are named under the table: those are the ones the yard is already exposed on.

## report departures

`sliphaven report departures --days 14` lists the boats leaving inside the window with the balance
still open on each: read the meter, settle the bill, give the deposit back. The office finds out it
forgot one when the boat is two miles out, so the list puts the day first and the money beside it.

## report disputes

`sliphaven report disputes --month 2026-12` lists the invoices queried in a window or still under
dispute when it opened: the reason, the money waiting, the days each query has stood and the day
it was answered. A dispute stops the fee and the reminders, so this is the money the marina
decided not to chase until somebody reads it.

## invoice reissue

`sliphaven invoice reissue INV-2026-0004 --reason "the wrong boat was billed" [--draft]` raises a
voided invoice again with the lines it carried, at the amounts it charged. A month raised by hand the
second time is how the berth fee goes back on and the power does not, and how a newer tariff creeps
into a bill the owner has already been told about: the replacement keeps the original's subject,
period and lines, and the difference between the two totals is printed so the office can see whether
anything moved.

Only a void invoice is raised again, and the reason the first one went is required. `--draft` leaves
the replacement for the office to read before it goes out. `invoice issue` posts the draft
and `invoice void` can discard an unissued draft without posting. A void of an issued bill
also restores any write-off. Follow the amounts shown by a refusal to undo a deposit with
`contract deposit unapply` or return cash with `payment refund`. An invoice with existing
credits stays on the books. Use `invoice credit` for any remaining reduction. For an extra line on a replacement use `invoice charge --invoice
NUMBER --kind KIND --description TEXT --amount MONEY --on DATE` on or after replacement issue.

## invoice resolve

`sliphaven invoice resolve INVOICE [--note TEXT] [--on DATE]` lifts a dispute and keeps the day
it was answered and the words used, because the next time the same bill is queried the office
should not have to work it out again.

## invoice dispute

`sliphaven invoice dispute INV-2026-0001 --reason "power charge looks wrong"` puts an
invoice under dispute. The bill stands: what stops is the late fee and the reminders,
because charging a penalty for not paying a bill the office is already checking is the
kind of mistake an owner remembers. The reason is required and goes into the audit
log; `invoice show` prints the dispute under the invoice, and the sweep names disputed
invoices in its own line instead of charging them.

`sliphaven invoice resolve INV-2026-0001` lifts it. Nothing is rewritten: the invoice
is an ordinary debt again, and the fee for the days since then accrues as it would
have. A dispute is refused on a draft, because a bill that has not been issued is
corrected rather than queried, and on a void invoice, which owes nothing.

## payment allocate

`sliphaven payment allocate --owner OWNER --amount 1300.00 --on 2026-06-15` spreads
one receipt over the invoices that owner still owes, oldest first, with the last
invoice taking the remainder. Each invoice gets its own payment row, so the
statement and the ledger stay per-invoice.

Refused: an amount above what the owner owes (the office can see the balance and
should record what was actually paid), an owner with nothing outstanding, and a
non-positive amount. `--dry-run` prints the split and writes nothing.

## report deposit-trend

`sliphaven report deposit-trend --months 6` shows what deposits moved each month and what the
marina held at each month end. The closing column is money it has to give back.

## report deposit-return

`sliphaven report deposit-return [--on DATE]` lists the contracts whose season has ended with the
deposit still held, longest held first. Closing a contract gives the deposit back, so what shows up
here is the contracts nobody closed: the boat left, the file stayed open, and the marina carries
somebody else's money into the next season.

## report deposit-owners

`sliphaven report deposit-owners --month 2026-05` shows whose deposits moved in a window: what
each owner put in, took back, had kept and had restored, and the net movement, largest first. The
figures come from the movements, not from what the contract agreed.

## report desk-day

`sliphaven report desk-day [--on DATE]` is the sheet the office reads before the day starts: what
came in by method, bills and extra charges, voids, credits, payment reversals,
deposits moved, refunds, write-offs, how many
invoices were queried and what is still held for owners. Each figure comes from the report that
owns it, and a day where nothing happened says so.

## report correction-rate

`sliphaven report correction-rate --months 6` shows how many power and water readings were taken
each month, how many of them had to be corrected, and the share that came to. One corrected reading
is an accident; a share that stays high is a question about how the round is taken.

## report cost-per-berth

`sliphaven report cost-per-berth --month 2026-05` puts each berth's revenue beside the repair money
spent on it inside the window, with the jobs, the net and the work as a share of the bill.
`--losing-only` leaves the berths whose work cost more than they billed, which is the list a winter
of work is planned from.

## report contractors

`sliphaven report contractors --month 2026-05` shows what each contractor was paid for the jobs
finished in the month, beside the estimates those jobs were opened with, so a job that came in over
its quote is visible before the next one is given out. A job with no contractor on it is counted as
the yard's own work.

## report credit-notes

`sliphaven report credit-notes --month 2026-05` lists the credit notes raised in the period with the
invoice, the owner, the amount and the reason, and groups the reasons so a marina that keeps
crediting the same thing is told what it keeps giving away.

## report deposit-cover

`sliphaven report deposit-cover [--covered-only]` lists the contracts that owe money while a deposit
is held against them, largest debt first, with what the deposit would settle and what would still be
outstanding. The deposit is the owner's money in the marina's account, and a contract behind on the
rent is the case it was taken for: the list is what `contract deposit apply` works from.

## report deposit-flow

`sliphaven report deposit-flow --month 2026-06` shows what deposits came in, went back and
were kept or applied to bills in a month, with opening, net and closing figures. It
says whether the figures reconcile: opening plus what moved must be what is held at the end.

## report deposits

`sliphaven report deposits` lists the contracts the marina is still holding money
for, largest first, with the deposit agreed on each and how much of it is held.
It is read from the deposit movements, so it agrees with the liability in the
ledger.

## report

| command | what it does |
| --- | --- |
| `report meter-gap [--on DATE] [--days N]` | running contracts whose meter has not been read, with the allowance left unread |
| `report occupancy --from DATE --to DATE` | occupied, closed and capacity days per berth, with utilisation. A closed day counts as occupied, because the berth can't be let; `closed` says how many of the occupied days were only a closure, with no boat and no hold |
| `report revenue (--month YYYY-MM | --from DATE --to DATE)` | revenue by charge kind and month |
| `report aging --as-of DATE` | receivables in 0-30, 31-60, 61-90 and 90+ buckets |
| `report ledger` | the trial balance, and whether it balances |
| `report backlog [--on DATE] [--late-only]` | open work orders, what each was estimated at and how late it is |
| `report berth-mix [--month YYYY-MM]` | revenue per berth class against the water that class occupies |
| `report berths [--month YYYY-MM] [--dock A] [--silent-only]` | what each berth billed, settled and still owes |
| `report arrears [--as-of DATE] [--late-fee-bps N]` | owners who still owe money, split into what is on a kept payment plan and what has to be chased | owners who still owe money, largest balance first, on that day or now, with the fee their overdue invoices have earned |
| `report season-turn [--on DATE] [--days N]` | contracts ending, deposits to return, agreements starting and meters unread around the day the season turns |
| `report summary [--month YYYY-MM]` | berths, active contracts, stays afloat, occupancy, outstanding, late fees charged |
| `report takings [--month YYYY-MM | --from DATE --to DATE]` | payments received, day by day, split by the method they came in, with what was later taken back |
| `report cash [--month YYYY-MM]` | money in, money out, and the balance the marina is standing on |
| `report collections [--month YYYY-MM] [--as-of DATE] [--months N] [--by-owner]` | what a month's billing came to, and how much of it was collected, credited, written off or still owed |
| `report write-offs [--month YYYY-MM]` | write-offs with reasons, with later recoveries shown as negative amounts in their own month |
| `report compliance [--on DATE] [--notice-days N]` | boats whose insurance or registration is missing, expired or about to run out |

## vessel document

`sliphaven vessel document renew VESSEL_ID --kind insurance --expires 2027-03-01` puts a new date on a
paper the boat already has: the policy number stays unless a new one is given, and a renewal that
would shorten the cover is refused, because that is a correction rather than a renewal.

`sliphaven vessel document record VESSEL_ID --kind insurance --expires 2027-03-01
[--reference POL-123]` puts a paper on file, and recording the same kind again
replaces the one it renews rather than adding a second row. `vessel document
list VESSEL_ID` shows what is on file, and `vessel document remove VESSEL_ID
--kind insurance` takes one off file when it was withdrawn or filed against the
wrong boat, leaving the removal in the audit trail.

`contract renew ID --quote` prints the season, the window, the tariff, the monthly amount, the
season total, the deposit that carries over and the insurance on file, and lists every reason the
renewal would be refused. It writes nothing, so the office can say the number on the phone and sort
out the papers before drafting.

With `require_insurance_to_renew` set to 1 (`marina set`), `contract renew`
refuses unless the insurance on file covers the season being drafted;
`--force REASON` renews anyway and records the reason. The setting is off by
default.

`report stale` adds a fourth kind to its list: a boat afloat with insurance that
has already lapsed.

`report day` carries the papers that run out within thirty days on any boat that
is on the water that day, so the morning board says it before the harbour master
does.

`sliphaven report compliance` reads those dates and names the boats that would
fail the question the harbour master asks: a paper that is missing, one that has
expired, and one that runs out within `--notice-days` (30 by default). A boat
whose insurance and registration are both in date does not appear, and
`compliant_vessels` counts it.

## report season-close

`sliphaven report season-close --days 120` is the closing checklist rather than the day the season
turns: every contract ending inside the window with the blockers named on it, a balance still open, a
deposit still held, no insurance on file, or cover that lapses before the contract does.

## report sublet-holders

`sliphaven report sublet-holders --from DATE --to DATE` lists who lent their berth in a window, with
the most nights first, how many lets, what the guests paid and the share the yard is owed. A holder
who lends the berth all season is running a business on a mooring the yard could have let itself, and
the office should know that before the renewal rather than after it.

## report sublets

`sliphaven report sublets --from DATE --to DATE` lists every berth lent to a guest in a window: the
holder, the guest, the berth, the nights, what the guest paid and the share the yard is owed for the
privilege. A sublet is money the marina earns without selling anything, and without this the office
only finds out it happened when a boat nobody knows is on the mooring.

A cancelled sublet stays on the report and counts for nothing: a cancelled one that still shows a
guest who arrived is the mistake worth seeing.

## report store-low

`sliphaven report store-low` lists every line at or below its reorder level with how much to order and
what the last delivery said it costs, so the order can be placed from the yard instead of from the
office. It is the shopping list before a bank holiday weekend, when the chandlery is shut and the
contractor is on the dock asking for shackles.

## report store-cover

`sliphaven report store-cover [--days 90] [--within 14]` says how long each line's stock lasts at the
rate it has been going out, the lines closest to running out first. The rate comes from what was
issued or written off in the window: a delivery coming in is not usage, and a count that corrects the
shelf is not a boat taking a fender. `--within` is how many days of stock counts as running short, and
a line nothing has left in the window is listed with `never`, which is stock sitting still and money
that could be spent elsewhere. It is the report that says whether a reorder level is anywhere near
right.

## report store-orders

`sliphaven report store-orders` lists the orders the yard is still waiting for, oldest first, with the
supplier, how many lines, what they are worth and how many days each has been open. An order that is a
fortnight old is the phone call to the supplier; an order nobody can name is stock the yard thinks is
coming and is not.

## report store-shrinkage

`sliphaven report store-shrinkage --from DATE --to DATE` lists what the shelf lost in a window: every
write-off with its reason, and every count that found less than the shelf said, with what each was
worth. Stock that went missing and stock that broke are the same money, and a yard that never reads
this buys the same fenders twice and blames the contractor.

## report store-prices

`sliphaven report store-prices --from DATE --to DATE` reads the deliveries of a window per line and
per month: what came in, at what price, and how far the last price has moved from the first, biggest
climb first. A fender that cost nine pounds in spring costs eleven by autumn, and the yard finds out
when the season's store spend is twice last year's with nothing on the shelf to show for it. A line
that has climbed is a line to re-price on the tariff before the margin quietly goes.

## report store-spend

`sliphaven report store-spend --from DATE --to DATE` says what the shelf cost in a window, by supplier,
dearest first, counting only the orders that arrived. It is the figure a season's running costs are
argued from, supplier by supplier, without anybody adding up delivery notes.

## report store-turn

`sliphaven report store-turn --from DATE --to DATE` says what actually came off the shelf for a boat
in a window, fastest first, and names the lines that moved once or not at all. It is the other half of
the reorder list: a line that moved once in a season is a line to stop stocking, and the shelf is where
the money goes to sit still.

## report store-usage

`sliphaven report store-usage --from DATE --to DATE` says what came off the shelf for each boat in a
window, dearest first, with the owner's name on it. It is the figure the office needs when a season
closes and somebody asks what the yard actually spent on the boats, and the one to read before a
contract is renewed at a price that assumed no fenders at all.

## report supplier-reliability

`sliphaven report supplier-reliability --from DATE --to DATE` counts the orders of a window per
supplier, slowest average first: how many were placed, how many arrived, how long they took, how many
are still open, how many arrived in pieces and how many were called off. An order that takes eleven
days is not a problem on its own; it is a problem when the same supplier takes eleven days every time
and the office keeps ordering from them because the catalogue is convenient. This is the page read
before placing the Friday order.

## report store-value

`sliphaven report store-value` puts a figure on the shelf at the price each line carries, and says how
much of that value sits in lines below their reorder level: money about to be spent rather than stock
sitting there.

## report manual-charges

`sliphaven report manual-charges --month 2026-05` lists the charges the office typed onto
invoices in a window, with the invoice, the owner, the kind, the words used and who typed
them, plus the kinds added up and the total. It reads the audit trail a manual charge
writes, so a tariff line never appears here.

## report power-allowance

`sliphaven report power-allowance --month 2026-05` shows what each berth drew against the allowance
its own tariff includes, and how far past it the berth went. `--over-only` leaves out the berths
that stayed inside, which is the list the next season's allowance is set from.

## report power-spikes

`sliphaven report power-spikes [--ratio 3.0]` puts every berth's latest reading against its own
median and lists the ones far above it. A heater left on and a meter failing look the same in a
marina-wide total; this compares each berth with itself, so the office looks at the berth before the
invoice goes out.

## report power-trend

`sliphaven report power-trend --months 6` repeats the power report month by month: what the meters
read, what the invoices charged, what the tariff's allowance left unbilled and what the electricity
earned. A gap that grows month after month is the allowance being eaten through.

## report position-trend

`sliphaven report position-trend --months 6` shows where the marina stood at the end of each month
in the window: cash, what is owed to it, what it holds for owners and what it had earned by then.
Every point is read from the same ledger as of its own month end, so the months compare.

## report position

`sliphaven report position` reads the ledger the way an owner asks at the end of a season: what is
in the bank, what is still owed to the marina, what it is holding for owners, and what it earned.
It also says whether the books balance, which a double entry always should. `--as-of DATE` reads
the position as it stood at the end of that day, so a closed month cannot be changed by a later
entry.

## report capacity-forecast

`sliphaven report capacity-forecast --months 6` shows how much of each month ahead is already sold by
the agreements on the books, how many berth-days are still free and what they are worth at the
berth-day rate. `--from 2027-01-01` starts the forecast at another month and `--daily-rate` prices it
at another rate.

## report cash

`sliphaven report cash --month 2026-06` answers the question an owner asks at the
end of a month: how much of the money in the bank is the marina's own. It starts
from the opening balance, adds what was taken and subtracts what was spent, which
gives the closing balance; then it splits that balance into money held for owners
as deposits and money the marina still has to collect, leaving `own_money` as
what is actually free.

Cash is read from the ledger, not from the invoice totals, so a voided invoice
takes its receivable back out and a deposit stays a liability until it is
refunded. `--json` reports every amount in cents.

## report dock-takings

`sliphaven report dock-takings --month 2026-05` shows what each dock paid in, split by method,
with the marina's total in the footer. A payment settles an invoice, the invoice belongs to a
contract, and the contract sits on a berth of a dock; a short stay lands under the berth it used.

## report takings-trend

`sliphaven report takings-trend --months 6` shows what the desk took each month, method by method,
with the count and the total per month. It answers whether the desk is taking less than it did.

## report takings

`sliphaven report takings --month 2026-06` is the desk's own sheet: every payment
received in the window, one row per day, one column per method, and a total row. It
is read against the drawer and the bank slip at the end of the day, so the figures
come from the payments themselves rather than from invoice totals.

A payment stays on its receipt day. The taken-back column shows reversals on their own
days, so a day can have negative net takings. The same applies to `report dock-takings`,
`report takings-trend` and `payment book`. Refunds appear in `report refunds` and `report cash`.

## report closures-ahead

`sliphaven report closures-ahead --from DATE --to DATE` lists the closures starting in a window with
what each takes out of service: the days, the berths (a dock closure takes every berth on it) and the
contracts and stays that overlap it. A closure is written down when the job is booked, usually weeks
before the crane arrives, and by then the berth is sold, sometimes several times over. The number that
matters is not the days closed but the boats that will have nowhere to be, so a closure with somebody
booked on it is marked `(move them)`.

## report churn

`sliphaven report churn --from 2026-01-01 --to 2027-01-01` lists the contracts that ended inside the
window and were not followed by another contract for the same boat, with what those berths billed
while the boat was there, the churn rate and the money that left. `--grace-days N` gives a renewal a
few days to be drafted before the boat counts as gone.

## report collections

`sliphaven report collections --month 2026-05 [--months N] [--as-of DATE] [--by-owner | --by-dock]`
shows the change in receivables. Billed plus late fees less collections, credits and write-offs
equals the change shown as still owed. A June receipt for May work counts in June. A month
with only a 500.00 receipt shows ?500.00 still owed. Use `report accounts` for closing balances.
Refunds and payment reversals reduce collections on their own days. Recoveries reduce write-offs.
`--as-of` cuts the window short. `collected_share` is zero when nothing was charged.
`--months` prints the months oldest first. The owner and dock breakdowns use the same days.

## export closures

`sliphaven export closures --out closures.csv` writes the works schedule: which berth or dock is
closed, from when to when, and the reason on it. The yard plans the season around it, and the office
checks it before promising a berth.

## export fuel-customers

`sliphaven export fuel-customers --from DATE --to DATE --out PATH` writes what each boat took off the
dock: the owner, the contract, the sales, the litres, the money and the margin. It is the sheet the
office takes to a renewal conversation with an owner who uses the pump every weekend.

## export fuel-movements

`sliphaven export fuel-movements --from DATE --to DATE --out PATH` writes every movement on the dock:
what came into the tank, what went out of it, what a dip or a loss changed, with the price and the cost
on each line. It is the sheet a supplier's query is answered from.

## export fuel-sales

`sliphaven export fuel-sales --from DATE --to DATE --out PATH` writes the pump's takings with the cost
of what went out of the tank beside them, so the margin is on the same line as the money.

## export churn

`sliphaven export churn --from 2026-01-01 --to 2027-01-01 --out churn.csv` writes the owners whose
contract ended inside the window without a renewal, with the berth, the day it ended and what the
berth billed.

## export collections

`sliphaven export collections --month 2026-05 --out collections.csv` writes the
month's billing per owner, one row each, with the columns `report collections`
adds up: billed, late fees, collected, credited, written off and still owed.
`--months N` writes a run of months ending on that one, so a season goes into one
file, and `--as-of DATE` reads the settlements only up to that day, the same rule
the report follows. A month with no movements writes just the header.

## water

`sliphaven water record --berth BERTH --contract CONTRACT --on DATE --litres N`
records the dial in litres. Use `--stay ID` for a visitor instead of `--contract`.
Use `--opening N` with the first dial or `--vacant` without an agreement as for
power. `water list --contract ID` shows the differences.

Use `sliphaven water swap A1 --on 2026-07-15 --old-serial W1 --new-serial W2
--closing 412 --opening 10` to change a water meter. Both dials are in litres.
Use `sliphaven water swaps A1` to see the history. As with power, record the
replacement's next reading after the change day.

A tariff that carries `--water-per-m3` prices those litres: the monthly run adds
one line per contract with metered water, and closing a stay adds one for the
litres its meter saw, priced per cubic metre and rounded to the cent once. The
money lands in `water_revenue`. A tariff with no per-cubic-metre price keeps
billing water at its flat nightly rate, which is what every marina did before
meters were read.

## export audit

`sliphaven export audit --month 2026-05 --out audit.csv` writes every audit event of the period,
oldest first, with the day, the actor, the action, the record it touched and the detail the command
wrote. `--who desk` narrows it to one actor.

## export backlog

`sliphaven export backlog --out backlog.csv` writes the open work orders with the site, the
contractor, the days open, the days late and the estimate, which is the sheet the yard takes onto
the dock.

## export aged

`sliphaven export aged --month 2026-12 [--by owner|dock] --out FILE.csv` writes the aged debt
sheet: one row per owner or dock, the 30/60/90 buckets and the total owed, with the marina's
total in the answer.

## export owner-trend

`sliphaven export owner-trend OWNER --months 12 --out FILE.csv` writes one owner's balance at each
month end: brought forward, charged, settled, owed and the deposit held.

## export duplicates

`sliphaven export duplicates --out pairs.csv` writes every pair of owner records that may be one
person, strongest evidence first. Work the sheet before statements go out and fold the real pairs
with `owner merge`; the rest stay on file with the reason they were flagged.

## export deposits

`sliphaven export deposits --out deposits.csv` writes every deposit movement with the owner, the
contract, the kind and the reason. A deposit is a liability rather than income, and the sheet is what
proves it: what came in, what was given back, what was applied to a bill and what was kept.

## export disputes

`sliphaven export disputes --month 2026-05 --out disputes.csv` writes the queried invoices with the
reason in the owner's words, the day the query was raised, the day it was answered, how long it has
stood and what is still owed. `--open-only` leaves the answered ones out. A query nobody answered
still appears in a later month, because it is still waiting.

## export contracts

`sliphaven export contracts --out contracts.csv` writes every contract with the owner, the boat's
registration, the berth, the season, the tariff, the dates and the deposit. It is the sheet the yard
takes to the pontoon to check who is where, and the one the accountant gets at the end of the season.

## export cost-per-berth

`sliphaven export cost-per-berth --month 2026-05 --out cost.csv` writes each berth's revenue beside
the repair money spent on it, with the net and the work as a share of the bill.

## export contractors

`sliphaven export contractors --month 2026-05 --out contractors.csv` writes what each contractor was
paid for the jobs finished that month, beside what those jobs were estimated at and how far over
they came in. With no month it writes the current one.

## export desk-day

`sliphaven export desk-day [--on DATE] --out FILE.csv` writes the day's money as a file: what came
in by method, bills, voids, credits, payment reversals, deposit movements, refunds, write-offs
and what is held.

## export account

`sliphaven export account OWNER --from DATE --to DATE --out FILE.csv` writes one owner's
account as a file: every line `report account` prints, with the running balance, and the
balance brought forward as the last row.

## export unbilled-work

`sliphaven export unbilled-work --out unbilled.csv` writes the finished jobs no invoice has been
charged for, with the day each finished, who did it and what it cost, which is the sheet the office
works through when the month's money is counted.

## export work-orders

`sliphaven export work-orders --out work.csv` writes every job with its site, contractor, dates, cost
and what of it reached an owner. The maintenance log is what the yard argues with the contractor from
and what the season review reads when somebody asks why the pontoon works cost what they did.

## export watchlist

`sliphaven export watchlist --out watchlist.csv` writes the accounts with money outstanding, oldest
debt first, with the age band, whether a plan is in place and whether anything is disputed. It is the
sheet the season review works from.

## export work-variance

`sliphaven export work-variance --month 2026-12 --out variance.csv` writes the jobs finished that
month beside what they were quoted at, which is the sheet the office takes to a contractor
conversation.

## export vessels

`sliphaven export vessels --out vessels.csv` writes every boat on file with its registration, type,
length, beam, draft and the owner it belongs to. The surveyor asks for it, the broker asks for it, and
the yard asks for it every time a berth has to be re-let.

## export vacancy

`sliphaven export vacancy --days 30 --out vacancy.csv` writes the berths free today and the ones
coming free inside the window, with the boat leaving, the day it leaves and what filling it is worth.

## export waitlist

`sliphaven export waitlist --out waitlist.csv` writes demand per berth class beside the berths that
class can still sell, with the longest wait and the boats per free berth. The pressure column is
blank when the class has nothing free to sell, because a ratio against nothing is not a number.

## export sublets

`sliphaven export sublets --from DATE --to DATE --out PATH` writes the berths lent to guests in a
window: the nights, the berth, the holder, the guest and how to reach them, what the guest paid, the
share in basis points and the share in money, with a cancelled sublet carrying the day it was called
off. It is the sheet the season-end review asks for.

## export store-orders

`sliphaven export store-orders --out PATH` writes the orders the yard is still waiting for: the day it
was placed, the supplier, how many lines, what it is worth and how many days it has been open. It is
the sheet the office takes to the supplier when the shelf is still empty.

## export store-prices

`sliphaven export store-prices --from DATE --to DATE --out PATH` writes what each line cost in each
month of the window, biggest climb first: the sheet for the conversation with the chandlery, where a
line that has moved is the one to argue about before the season starts rather than after the spend
lands.

## export store-substitutes

`sliphaven export store-substitutes --out PATH` writes which line the yard hands over when the one
asked for is not on the shelf, with whether the substitute is in stock and the note about which way
round the swap is safe. It is the sheet that goes up behind the counter, and the difference between a
boat waiting a week for a fender and a boat leaving with a bigger one.

## export store-usage

`sliphaven export store-usage --from DATE --to DATE --out PATH` writes what each boat took off the
shelf in a window: the owner, the contract, how much stock and what it was worth when it went. It is
the sheet a season-end review is argued from, and the one to read before a contract is renewed at a
price that assumed no fenders at all.

## export store-items

`sliphaven export store-items --out PATH [--low]` writes the shelf: code, name, unit, what is on hand,
the reorder level, what a unit costs, what the line is worth, and whether it has to be bought again.
The sheet the office takes to the chandlery.

## export store-movements

`sliphaven export store-movements --from DATE --to DATE --out PATH` writes every movement on the shelf
in a window with the reason on each line: what came in, what went onto a boat, what was written off
and what a count found. It is the sheet that answers a shelf count that does not match.

## export statements

`sliphaven export statements --month 2026-12 --out statements/` writes every owner's statement for
the month into a directory, one CSV each, named for the owner and the month. An owner with nothing
to report in the month gets no file rather than a blank sheet, and the directory is made if it is
not there.

## export supplier-reliability

`sliphaven export supplier-reliability --from DATE --to DATE --out PATH` writes the orders of a window
per supplier, slowest average first, with how many are still open and how many arrived in pieces. It
is the sheet for the conversation about who the yard buys from.

## export tariffs

`sliphaven export tariffs --out tariffs.csv` writes every tariff in the order it took effect, with
the price, the day it started and what moved from the plan before it.

## export waitlist-funnel

`sliphaven export waitlist-funnel --month 2026-05 --out funnel.csv` writes what became of the waiting
list in the period, as a measure-and-count sheet.

## export plan-schedule

`sliphaven export plan-schedule INV-2026-05-0001 --out plan.csv` writes a payment plan instalment by
instalment with what is met and what is still due, which is the sheet the office sends an owner who
asked what they owe and when.

## export trends

`sliphaven export trends --months 12 --out FILE.csv` writes one row per month: billed, collected,
still owed, cash, receivables, deposits held and revenue earned by that month end. It is the sheet
an owner reads before a year-end conversation, and every column comes from the report that owns it.

## export audit

`sliphaven export audit --from DATE --to DATE --out FILE` writes every change the
tool recorded in that window: when, who, what they did, which record it touched
and the detail it kept. It is the file an accountant asks for at year end and the
one an insurer asks for after a claim, and it is read-only.

## import payments

`sliphaven import payments --file statement.csv [--dry-run]` records the month's
receipts from a bank export. The file needs `date`, `amount` and `reference`
columns and may carry `method`; the reference only has to contain an invoice
number, so `BGC INV-2026-0001 FISHER` finds that invoice. Dates are read as
`YYYY-MM-DD`, `DD/MM/YYYY` or `DD.MM.YYYY`, and a blank method is a transfer.

A row that cannot be applied (unknown reference, an amount above what the
invoice still owes, an invoice already settled) is reported with its line number
and left alone; the rest of the file still applies and the command exits 1.
`--dry-run` reports the same rows and writes nothing.

### import berths

`sliphaven import berths --file berths.csv` creates one berth per row on the dock the row names, from
a sheet with `dock, code, class, length_m, beam_m` and optionally `depth_m, power_amps, water`. A row
that names a dock that is not there, or a length that is not a number, is reported with its line
number and the rest of the sheet still lands. Running the same sheet twice skips what is already on
the dock rather than doubling it, and `--dry-run` reports the whole thing without writing.

### import contracts

`sliphaven import contracts --file season.csv [--activate]` creates one contract per row from a sheet
with `owner, registration, dock, berth, plan, start, end` and optionally `deposit`. The owner is
matched by email and then by name, the boat by registration, and the berth by code on the dock the
row names: nothing is created on the way past, so a typo is a row with its line number and the rest of
the season still lands. `--activate` puts the imported contracts in force.

### import water

`sliphaven import water --file water.csv` records one water dial figure per row from a sheet with
`berth, date, litres`, attaching each to whichever agreement held that berth that day. A reading
already on file counts as skipped, so the same sheet can be run twice, and a row for a berth nobody
was on is named with its line number.

## import meters

`sliphaven import meters --file readings.csv [--dry-run]` records the readings
dock staff write down on their round. The file needs `berth`, `date` and `kwh`
columns. Enter the dial in kWh to three
decimals, and dates are read as `YYYY-MM-DD`, `DD/MM/YYYY` or `DD.MM.YYYY`.

A row names no agreement, because nobody on the pontoon knows contract ids: the
importer finds the contract (active or suspended) that covered that berth that
day, and the stay that was booked in when no contract covers it. A day with a
contract and a stay on the same berth is refused rather than guessed at, as is a
berth with nothing on it. A reading already on file counts as skipped, so the
same file can be run twice; the other refusals are reported with their line
number and the command exits 1.

## healthcheck

`sliphaven healthcheck` answers whether the tool can work: the database answers,
the schema is at the version this build ships, foreign keys are on, the file
accepts a write, the volume has room and the clock reads. Status 0 when every
check passes, 2 when one fails, with the failing check named. The container's
`HEALTHCHECK` runs it, and CI runs it against a seeded database.

## metrics

`sliphaven metrics [--out PATH]` prints the marina's numbers in the Prometheus
text exposition format: berths, occupied berths, occupancy ratio, running
contracts, vessels afloat, the waiting list, invoices issued, money outstanding,
ledger entries, the deposits held and the schema version. `--out` writes the same text to a file,
which is what node-exporter's textfile collector reads.

## db verify

`sliphaven db verify` runs the rules that span tables, on demand: every ledger
group balances, no berth holds two running contracts or two live stays at once,
a contract's vessel belongs to the owner on the contract, an invoice total is the
sum of its lines, payments and credit notes never exceed a total, the payments
recorded for an invoice add up to its paid total, a contract ends after it
starts, an invoice points at a contract or stay that exists, a contract never
holds more than the deposit agreed on it, and the deposits held agree with the
liability in the ledger.

It exits 0 with "no findings", or 1 with the offending rows, so it can run in a
cron job or after a restore. `db check` is the SQLite-level integrity check;
`db verify` is the business rules on top of it.

## export

| command | what it does |
| --- | --- |
| `export invoices (--month YYYY-MM | --from DATE --to DATE) --out PATH` | every invoice in the period, one row each |
| `export occupancy --from DATE --to DATE --out PATH` | occupied and capacity days per berth |
| `export collections [--month YYYY-MM] [--as-of DATE] [--months N] --out PATH` | one row per owner per month: billed, late fees, collected, credited, written off, still owed |
| `export statement --owner ID --from DATE --to DATE --out PATH` | one owner's charges, payments and running balance, with the late fees named inside the charges |

Exports are written mode 0600. A statement is dated by transaction date: an
invoice belongs to the day it was issued, not to the period it covers.

## report arrivals

`sliphaven report arrivals --days 14` lists the boats due in inside the window in arrival order, with
the berth each is booked on and the day its insurance runs out. A boat arriving without cover in date
is a conversation at the gate with the owner already on the pontoon, and the list is how the office
sees it a week out.

## report audit-summary

`sliphaven report audit-summary --month 2026-05` counts the audit events of the period by actor and by
action, with the busiest action for each and the events per day. `--who desk` narrows it to one
actor.

## audit

| command | what it does |
| --- | --- |
| `audit list [--limit N]` | the most recent changes |
| `audit show --entity ENTITY --id ID` | every change to one record |

## db

| command | what it does |
| --- | --- |
| `db migrate` | apply the migrations this build ships |
| `db check` | SQLite integrity check and schema version |
| `db versions` | the migrations recorded in the database |
| `db backup PATH` | write a consistent copy, mode 0600, and check it |
| `db restore PATH --yes` | replace the database with a checked copy |
| `db size` | the file, its pages, and how many of them hold nothing |
| `db tables` | rows per table, largest first, with the tables that carry the growth marked |
| `db compact [--force]` | rewrite the file without the empty pages and report what came back |

## remind batch

`sliphaven remind batch --channel email --on 2026-12-28 [--dry-run]` works the whole chase list in one
sitting, writing to each invoice at the step it has reached: first, second or final. An invoice whose
ladder is finished is named rather than written to, because a fourth letter is not a fourth warning,
it is a decision nobody made. `--dry-run` shows who would be written to and writes nothing.

## remind invoice

`sliphaven remind invoice INV-2026-0001 --channel email --on 2026-06-16 --note "promised a
transfer"` records that the office wrote to an owner. The ladder is fixed and climbs one
step per reminder: a **first** note, a **second**, then a **final** notice that says what
happens next. A fourth is refused rather than recorded, with the two ways out named —
suspend the contract, or write the invoice off — because a fourth letter is not a fourth
warning, it is a decision nobody made.

The step is stored with the reminder, not counted when it is read: a reminder removed by
hand would otherwise renumber the ones after it. `report reminders` carries the step of
the last notice and what comes next, so the office knows whether it is writing for the
first time or closing the file.

## remind plans

`sliphaven remind plans --channel email --on 2026-12-28 [--dry-run]` writes to every owner whose
payment plan has slipped, in one sitting, naming the instalment that went past rather than the chase
ladder's next step: an owner on a plan is not the same conversation as an owner ignoring a bill. The
owners keeping to their schedule are left alone, because chasing somebody who is paying teaches them
to stop answering. `--dry-run` shows who would be written to and writes nothing, and `--limit` stops
a run that has turned into a mail merge.

## payment book

`sliphaven payment book --from DATE --to DATE [--method cash]` lists what the desk took
over a closed range of days, with the total to bank and a line per method for the
paying-in slip. The total is the sum of the rows above it. A window wider than 400 days is
refused as a report rather than a drawer.

The book counts receipts on the day received. It subtracts reversals from the kept total
by method in the range containing the reversal day, even for an earlier receipt. Later
reversals leave the original range unchanged.

## payment receipt

`sliphaven payment receipt --payment pay_...` prints the slip the desk hands an owner: the
invoice, what was received and by which method, the reference if there was one, and what
is still owed. It reads the invoice's own balance a second later, so the slip and the
screen cannot disagree. A paid bill reduced by a correction shows the refundable excess as
`available_cents` in JSON. The latest receipts are released first.

## payment reverse-batch

`sliphaven payment reverse-batch --reference BATCH-77 --reason "the bank returned the slip"` takes
back every payment still standing on one reference. A bank returns a deposit slip rather than one
cheque, so the office records one event: each payment keeps its own row and each invoice owes its
money again. A reference with nothing still standing on it is refused rather than reported as done.

## payment refund

`sliphaven payment refund --invoice INV-2026-0001 --amount 100.00 --reason "boat left a
month early"` records money handed back. The three ways to reduce what an invoice is owed
are different: a credit note says the marina charged too much and reduces the bill, a
write-off says the marina will never see the money, and a refund says the marina has the
money and is giving it back — the only one of the three that moves cash out.

Add `--payment PAYMENT_ID` to `payment refund --invoice INVOICE --amount MONEY --reason TEXT`
to return only excess available on that receipt. This form refuses a second return of the
same excess. Omit it for an ordinary refund that reopens debt.

A refund can never exceed what the invoice has taken, and the refunds on one invoice can
never exceed its payments, which is checked when the refund is recorded and again by
`db verify`. The invoice owes the money again by the same amount, because the work was
billed and is no longer paid for; `report collections` nets the refund off what it counts
as collected, so the month's figures still add up.

## payment plan

`sliphaven payment plan create --invoice INV-2026-0001 --instalments 4 --reason "owner pays
monthly"` writes a schedule for one invoice: the balance split into equal parts, each with
its own day, thirty days apart unless `--every-days` says otherwise. The cents left over
go on the last part, so the instalments add up to the balance exactly and nobody pays a
rounding difference.

The schedule is stored as rows rather than re-derived from the invoice, because what was
agreed is what was agreed even if the bill moves afterwards. An invoice carries one plan
at most, and a settled invoice needs none. `payment plan show --invoice INV-2026-0001
[--on DATE]` answers the only question the office asks afterwards: what should have come
in by that day, what has, and what is next.

## report plan-late

`sliphaven report plan-late [--on DATE]` lists the plans behind schedule, the longest wait first:
how many instalments were met, how much is behind and how late the oldest unmet one is. A plan that
slipped is a conversation, so the list is ordered by who has waited longest.

## report plan-schedule

`sliphaven report plan-schedule INVOICE [--on DATE]` lays a payment plan out instalment by
instalment: the day each one falls due, the amount, how much of it the money received already
covers, what is still due and the running total. Money is applied to the earliest instalments
first, which is what the office would say out loud.

## payment import

`sliphaven payment import --from-file statement.csv [--dry-run]` posts a bank statement as payments.
The sheet has five columns: `invoice`, `amount`, `method`, `received_on`, `reference`. Every row is
matched to an invoice before anything is written, so a statement with one line the marina cannot
place is refused whole rather than half-posted.

The same statement can be read again. A line whose invoice, amount, method, day and reference are
on file already is left out and named, here and in `import payments`. Two equal lines in one
statement are two payments. A payment that was reversed doesn't count as on file. `payment record`
refuses a second payment with the same reference, day, method and amount unless `--again` is given.

## report payment-speed

`sliphaven report payment-speed --months 6` shows, for the invoices issued in each month, how many
were settled, how many days they took on average and what is still unpaid. Collection says how much
came in; this says how fast.

## report plan-cash

`sliphaven report plan-cash [--on DATE] [--months N]` turns the plans in force into the
money they put in each month ahead: the instalments that fall due, one row per month, and
what they add up to. The office agrees a schedule because it needs to know what is coming,
and this is that answer. A cancelled plan contributes nothing — a promise nobody is keeping
is not a forecast — and an instalment whose day has passed is not counted twice.

## report duplicates

`sliphaven report duplicates [--owner ID]` lists the owner records that may be the same person
twice, with the reason they were paired: a shared phone, email or tax id first, a shared name after,
because a name alone is common enough to be noise. Each pair is one `owner merge` away from being
one account.

## report exposure

`sliphaven report exposure` puts every owner's held deposits beside what they still owe, with the
net and the part of the debt no deposit stands behind. `--exposed-only` narrows it to the owners
whose debt is bigger than their deposit, which is the list that decides who is asked for a top-up.

## report fee-accrual
report finding-aging

`sliphaven report fee-accrual [--on DATE] [--stop-after-days N]` says what a late-fee sweep would
charge today, invoice by invoice, without charging anything, and why an invoice the sweep would
skip is skipped: under dispute, on a plan being kept, or past the collection line.

## report walk-load

`sliphaven report walk-load --from DATE --to DATE` counts the walks of a window by the person who did
them, with what each one's walks found and the urgent share of it. A walk that turns up nothing every
time is either a yard with nothing wrong or somebody going round without looking, and this is the only
way to tell them apart. It is not a league table: it is the question of whether the rota is being
worked at all, which is why the findings on the quietest walk are on the last line.

## report walk-coverage

`sliphaven report walk-coverage [--days 30] [--stale-only] [--dock A]` goes round the yard berth by berth and
says when the last walk that covered it was, longest-unwalked first. A berth nobody has ever walked
comes first of all, because it has gone longest and because nobody has looked at it. A walk recorded
against a dock covers the berths on that dock, and a walk recorded with no dock is the whole yard and
covers every berth, which is what the person writing it down meant. `--stale-only` keeps the berths
past the interval and `--dock` narrows the answer to one pontoon, which is what the person going
round on Saturday morning wants. Each line carries the findings still standing on the berth, so the
list that says where to walk next is also the list that says what to look at when you get there.

## report waiver-trend

`sliphaven report waiver-trend --months 6` shows what the office gave back in late fees each month.

## report fee-trend

`sliphaven report fee-trend --months 6` repeats the late fees month by month: what was charged, what
was waived and what the marina kept. Charging a fee and waiving it are two decisions by two people,
and the series is what shows whether the second is quietly undoing the first.

## report fee-waivers

`sliphaven report fee-waivers --month 2026-06` lists the late fees given back in a period with
the invoice, the owner, the money and the words used, then the reasons added up largest first.

## report follow-ups

`sliphaven report follow-ups [--on DATE] [--within N]` is every promise the office made itself in a
note, oldest first, with how many days late each one is. A note with a day on it is work, and a
promise nobody counts is one nobody keeps: two follow-ups a day late is a yard that is busy, eleven a
month late is a yard where notes go to be forgotten, and the lateness column is what tells the two
apart. `--within` brings the next few days in beside the ones already due.

## report finding-chase

`sliphaven report finding-chase` lists the standing findings with the last thing said about each,
never-chased first, with how many notes are on it. The office rings the contractor about the cleat
twice a week and writes down what came back; a finding with no note on it is a finding nobody has
asked about since the walk, and the last line on this list is the answer the owner gets at the gate.

## report finding-trend

`sliphaven report finding-trend [--months 6]` puts findings raised against findings closed month by
month, with the net, the urgent share and how long the ones that closed took. One walk says what is
wrong today; the months together say whether the yard is winning. A yard that raises nine a month and
closes eight has a growing list and a season coming, and a month with nothing raised is not a good
month if nothing was closed either: it is a month nobody walked the dock.

## report forfeits

`sliphaven report forfeits --month 2026-11` lists the deposits the marina kept in a window
with the reason on each line, the reasons added up largest first, and the total. A forfeit
is revenue with a story attached, and the grouped reasons show a berth that keeps costing
owners money.

## report deposits-due

`sliphaven report deposits-due [--on DATE] [--grace-days N]` names the deposits the marina
is still holding for a berth that was given up more than the grace period ago, with how long
each has been held. A deposit is the owner's money, and holding it past the season it was
taken for is how an office ends up owing somebody money it has already spent.

## report refund-trend

`sliphaven report refund-trend --months 6` shows what the marina handed back each month and how many
refunds that was, which is how a berth that keeps refunding shows up.

## report refunds

`sliphaven report refunds --month 2026-05` lists the money handed back in a window with the
invoice, the owner, the amount, the channel and the reason, then the totals per channel and
per reason. It sits beside the takings: what came in, what went out, and why.

## report plans

`sliphaven payment plan cancel --invoice INV-2026-0001 --reason "owner stopped paying"` calls
the arrangement off. The days already agreed stay on file — a plan that vanishes leaves
the office unable to say what was arranged when the debt is questioned later — but the
plan stops holding the late fee back, and the invoice is an ordinary late debt again. One
plan is in force per invoice, and a cancelled one does not block a new agreement.

`sliphaven payment plan revise --invoice INV-2026-0001 --instalments 3 --reason "owner asked to
stretch it"` agrees a new schedule from what is still owed. The old one is called off rather
than edited, so the record can still answer what was agreed before, and the new plan splits
the balance that is left, so a payment already made is not asked for twice.

`sliphaven report plans [--on DATE]` is the book of payment plans: every schedule agreed
with an owner, most behind first, with what should have come in by that day, what has, and
how much is behind in total. A plan is only worth writing down if somebody reads it, and
this is the list the office works through when it chases money.

## Commands the reports and the desk rely on

| command | what it does |
| --- | --- |
| `contract shorten --end DATE` | end a running contract early and say what the unused days are worth as a credit |
| `plan revise CODE --from DATE` | write a new version of a tariff from a date, carrying its power tiers over |
| `stay shorten STAY_ID --to DATE [--dry-run]` | bring a departure forward and price the nights it gives up |
| `stay no-show STAY_ID --on DATE` | record that a booked boat never arrived, and invoice the night it held |
| `work assign WORK_ID [CONTRACTOR] [--due DATE]` | name the contractor on an open job, or take the name back off |
| `work promise WORK_ID --due DATE` | move the day a job is promised for, keeping the contractor on it |
| `work reopen WORK_ID --reason TEXT` | put a job closed by mistake back on the open list, keeping the cost so far |
| `work done WORK_ID [--on DATE] [--cost MONEY]` | close a work order, with the day and what the contractor charged |
| `work bill WORK_ID --invoice ID --reason TEXT [--markup PERCENT] [--amount MONEY]` | put a finished job's cost on an owner's invoice, once |
| `report forecast [--from DATE] [--weeks N]` | how full the marina will be, week by week |
| `report lost [--month YYYY-MM]` | the enquiries the marina could not take, and what they were worth |
| `report maintenance [--month YYYY-MM]` | what the docks cost to keep, per berth and per dock |
| `report late-fees [--month YYYY-MM] [--by-owner]` | late fees charged in a period, listed or added up per owner, with the total |
| `report turnover [--month YYYY-MM]` | how long boats stay and how often a berth changes hands |
| `report unbilled [--month YYYY-MM]` | agreements an issued invoice does not cover yet |
| `report unread [--month YYYY-MM]` | meters nobody read before the month is billed |

## Command index

Every command the parser accepts, and nothing else: the test beside this file
compares this list with the command line, so a command that is written here but
not wired, or wired but not written here, fails the build.

## Passing a negative number

An option value that starts with `-` looks like another option to the parser, so a
negative number goes after `--`:

```console
$ sliphaven marina set grace_days -- -1
a marina setting cannot be negative [input.invalid]
```

The value reaches the rule that knows why it is wrong, and the refusal is the
tool's own rather than a parsing error.

<!-- commands:start -->
```text
audit list
audit show
berth add
berth finding
berth finding close
berth finding list
berth finding note
berth finding reopen
berth finding show
berth finding work
berth free
berth hold
berth hold add
berth hold book
berth hold extend
berth hold list
berth hold release
berth hold show
berth inspect
berth inspect-sheet
berth inspection
berth inspection list
berth inspection show
berth list
berth remeasure
berth show
berth status
berth swap
berth stay-swap
closure add
closure extend
closure impact
closure list
closure remove
contract activate
contract close
contract create
contract deposit
contract deposit apply
contract deposit refund
contract deposit forfeit
contract deposit restore
contract deposit show
contract deposit transfer
contract deposit unapply
contract deposit take
contract extend
contract list
contract move
contract renew
contract resume
contract shorten
contract show
contract sublet
contract sublet add
contract sublet cancel
contract sublet list
contract suspend
contract terminate
contract transfer
db backup
db check
db compact
db migrate
db restore
db size
db tables
db verify
db versions
demo seed
dock add
dock list
dock show
export account
export aged
export backlog
export audit
export berth-condition
export berth-history
export berth-swaps
export berth-mix
export berths
export collections
export churn
export closures-ahead
export closures
export capacity-forecast
export contractors
export contracts
export cost-per-berth
export hold-outcomes
export holds
export inspection-walks
export invoices
export leakage
export ledger
export meter-corrections
export meter-swaps
export moorage-mix
export fuel-customers
export follow-ups
export fuel-dips
export fuel-movements
export fuel-sales
export gaps
export occupancy
export open-steps
export owner-notes
export payment-speed
export plan-schedule
export payments
export reminders
export renewals
export reversals
export refunds
export fee-waivers
export exposure
export owner-trend
export owners
export desk-day
export deposits
export disputes
export duplicates
export revenue
export season-close
export trends
export unbilled-work
export work-orders
export work-variance
export vacancy
export vessels
fuel deliver
fuel dip
report fuel-customers
report fuel-dips
report fuel-losses
report fuel-margin
report fuel-prices
report fuel-sales
report fuel-stock
report fuel-trend
fuel history
fuel loss
fuel price
fuel sell
fuel tank
fuel tank add
fuel tank list
invoice charge-fuel
export waitlist
export water-corrections
export waitlist-funnel
export watchlist
export statement
export stays
export statements
export store-items
export store-movements
export store-orders
export store-prices
export store-substitutes
export store-usage
export sublets
export supplier-reliability
export tariffs
export walk-sheet
healthcheck
import berths
import contracts
import meters
import owners
import payments
import tariffs
import vessels
import water
invoice charge
invoice charge-store
invoice charge-sublet
invoice charges
invoice charge-reverse
invoice credit
invoice dispute
invoice write-off-stale
invoice late-fee
invoice reissue
invoice resolve
invoice issue
invoice list
invoice run
invoice show
invoice void
invoice waive-fee
invoice write-off
marina backup
marina set
marina setup
marina show
meter list
meter correct
meter history
meter record
meter swap
meter swaps
metrics
owner add
owner contact
owner list
owner merge
owner note
owner note add
owner note amend
owner note done
owner note due
owner note find
owner note pin
owner note unpin
owner note remove
owner note list
owner show
payment allocate
payment import
payment book
payment list
payment plan
payment plan cancel
payment plan create
payment plan revise
payment plan show
payment receipt
payment record
payment refund
payment reverse
payment reverse-batch
remind batch
remind invoice
remind plan
remind plans
report reminders
plan add
plan list
plan revise
report account
report accounts
report aged
report aged-docks
report aged-trend
report aging
report arrears
report arrivals
report audit-summary
report backlog
report berth-condition
report berth-history
report berth-swaps
report berth-mix
report berths
report capacity-forecast
report cash
report churn
report closures-ahead
report collections
report compare
report compliance
report credit-notes
report day
report contractors
report correction-rate
report cost-per-berth
report departures
report deposit-cover
report deposit-flow
report desk-day
report deposit-owners
report deposit-return
report deposit-trend
report documents
report disputes
report dispute-trend
report dispute-owners
report dock-takings
report duplicates
report contract-account
report deposits
report deposits-due
report forfeits
report exposure
report fee-accrual
report fee-trend
report finding-aging
report finding-chase
report finding-trend
report fee-waivers
report waiver-trend
report walk-coverage
report walk-load
report follow-ups
report forecast
report gaps
report hold-outcomes
report holds
report late-fees
report leakage
report ledger
report lost
report maintenance
report moorage-mix
report meter-corrections
report meter-swaps
report meter-gap
report no-shows
report occupancy
report occupancy-trend
report manual-charges
report overdue
report open-steps
report owner-notes
report payment-speed
report plan-cash
report plan-late
report plan-schedule
report position
report position-trend
report owner-trend
report plans
report refunds
report refund-trend
report power
report power-spikes
report power-allowance
report power-trend
report renewals
report reversal-owners
report reversal-trend
report reversals
report renewal-value
report revenue
report revenue-docks
report stale
report season-close
report store-low
report store-cover
report store-orders
report store-shrinkage
report store-prices
report store-spend
report store-turn
report store-usage
report store-value
report supplier-reliability
report sublet-holders
report sublets
report season-turn
report summary
report takings
report takings-trend
report tariffs
report turnover
report unbilled
report unread
report unbilled-work
report vacancy
report waitlist
report waitlist-funnel
report watchlist
report water
report water-corrections
report water-trend
report write-offs
report work-margin
report work-variance
report write-off-trend
stay cancel
stay checkin
stay checkout
stay create
stay extend
stay list
stay move
stay shorten
stay no-show
stay quote
store count
store history
store issue
store issue-sheet
store item
store item add
store item level
store item substitute
store item substitute add
store item substitute list
store item substitute remove
store item list
store item merge
store item price
store item retire
store order
store order add
store order cancel
store order drop-line
store order from-low
store order line
store order list
store order receive
store order show
store supplier
store supplier add
store supplier list
store supplier show
store receive
store write-off
vessel add
vessel document
vessel document list
vessel document record
vessel document remove
vessel document renew
vessel list
vessel measure
vessel show
vessel transfer
water correct
water history
water list
water record
water swap
water swaps
waitlist add
waitlist expire
waitlist list
waitlist offer
waitlist place
waitlist promote
waitlist withdraw
work add
work assign
work bill
work cancel
work done
work list
work step
work step add
work step done
work step list
work step remove
work promise
work reopen
```
<!-- commands:end -->

## report meter-swaps

`sliphaven report meter-swaps --from 2026-07-01 --to 2026-08-01 [--berth A1]` lists every meter
change in a window with both serials and the reading on each side, and totals the old
meters' closing dial figures. It is the answer to the question a bill that jumps gets: the figure the owner
reads off the pillar is a different meter's figure, and this says when it changed and what it said
before it went. A window longer than a year is refused as a report rather than a question about one
bill.

## report meter-corrections

`sliphaven report meter-corrections --month 2026-12` lists the readings corrected in the period with
both figures, the berth, the agreement and the reason, and how much consumption the corrections
moved, and what it moved on a bill that had already gone out. A correction is a small event with a
long tail, so the list carries the reason rather than only the total.

## export inspection-walks

`sliphaven export inspection-walks --from DATE --to DATE --out PATH` writes the dock walks of a window
with what each found: the day, who went round, the findings, the urgent share of them, how many are
still standing, and the berths they were on. It is the season's record of the pontoon being looked at,
which is what the office reaches for when an insurer asks whether the yard walks its docks.

## export closures-ahead

`sliphaven export closures-ahead --from DATE --to DATE --out PATH` writes the closures starting in a
window with the boats already booked onto them, the sheet for the works meeting: which pontoon shuts
when, for how long, and who has to be moved off it.

## export follow-ups

`sliphaven export follow-ups [--on DATE] [--within N] --out PATH` writes every promise waiting on the
desk with how late it is: the day it was set for, the days since, the account and what was promised.
It is the sheet the desk works through on a Monday, and a promise a month late is a phone call
somebody has to make before the owner makes it for them.

## export fuel-dips

`sliphaven export fuel-dips --from DATE --to DATE --out PATH` writes the dips of a window tank by
tank: how many, the litres they added to the gauge, the litres they took off, and the net. It is the
sheet for the conversation with whoever fills the tanks, because a row that says a tank was dipped
down every time is fuel paid for and never sold.

## export walk-sheet

`sliphaven export walk-sheet --out walk.csv [--days 30] [--all] [--dock A]` writes the berths that need a walk
in the format the walk comes back in: the berth column filled, the severity and the finding empty for
the person on the pontoon to write. The same file goes back through `berth inspect-sheet`, so nothing
is retyped and no berth is left off because somebody could not remember which ones the last walk
skipped. A line nobody wrote on is a berth that was looked at and was fine; a line with the berth and
only one of the other two is refused, naming the line, because a half-written line is a finding
somebody meant to record.

## export meter-swaps

`sliphaven export meter-swaps --from DATE --to DATE --out PATH` writes the meter changes in a window
to a sheet: the day, the berth, both serials, the reading the old meter closed at and the one the new
meter opened on. It is the sheet the office sends when an owner asks why the bill for a month does not
match the pillar.

## export meter-corrections

`sliphaven export meter-corrections --month 2026-12 --out corrections.csv` writes the readings
corrected that month, with the day the reading was taken, the day it was corrected, both figures,
what the correction moved on a bill that had already gone out, and the reason.

