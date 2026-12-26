# Approve a simulated recovery

A dispatcher has chosen the first [Hall repair option](recovery.md).
Technician 33 can take the job at 13:10 and keep the locked 14:00
appointment. Save that choice so the next dispatcher can see the full
schedule, including the visits that stayed put.

Run the source commands below from the repository root with Python 3.10
or later. They create files under `local/`, which Git ignores. Use fresh
filenames for independent command-line simulations. No command sends
messages, dispatches technicians or changes payroll.

## Approve on the board

Start the [installed board](install.md) with `field-service-board` or
run this command from the checkout.

```sh
python -m planner.board --local
```

The local board opens a temporary address on `127.0.0.1` in your
browser. Keep the terminal open. Add `--no-open` to print the address
without launching a browser. The standalone `dist/board.html` supports
previews only.

1. Select **Hall repair**, **Absence** and **Option 1**. Confirm that
   the Hall moves to technician 33 at 13:10 and the Gate stays at 14:00.
2. Choose **Approve option 1**. The board checks that the original day
   still matches the preview, then independently checks the exact
   assignments again. If the day has changed, restart the board and
   review it again.
3. Check the confirmation for the file and approval time. A check mark
   identifies each changed visit on the map and schedule. Select the
   Hall to compare its original and approved details. **Show forecast**
   and **Reset** leave the saved file intact.

For a partial plan, choose **Team day → Absence → Tech 38 → Option 1**.
Check **Keep Market V301 open for rescheduling** to acknowledge the gap.
Only the five covered visits are approved. V301 stays uncovered. A
blocked day has no approval action. The board grants no overtime.

## Reopen on the board

Press **Ctrl+C** in the terminal to stop the board. Start it again
with the same command and select **Saved decisions**.
The list shows the latest approvals first. Each row identifies the
disruption, approval time in UTC and how many visits were covered.

Open **Hall repair · Tech 11 absent**. Select the Hall visit, then switch
between **Original day** and **Approved plan**. For the first option
above, the visit moves from technician 11 at 13:00 to 33 at 13:10.
The selection stays on the Hall as the route and schedule change.
For the partial decision, open **Team day · Tech 38 absent** and
select the Market visit to see the work still owed to the customer.

This view is read-only. It uses the original day stored in the file
and rechecks the approved assignments each time you open it. It works
even if the example has changed or is missing. **All saved decisions**
returns to the list. **Simulation** opens the current examples.

The list covers regular-shift decisions for the two board examples
in the [active decision folder](install.md#where-files-go). The board
cannot show a missing, damaged or mismatched record as an approval.
Other decisions remain available and no file is repaired or replaced.
For command-line decisions or a detailed validation message, use
`--reopen` with the file path.

```sh
python -m planner.day local/board/hall-repair-absent-11.json --reopen
```

Each example has one decision file per absent technician or new repair
finish time. For example, a 13:00 finish at the Mill uses
`local/board/team-day-overrun-1300.json`. All options for that disruption
share the file. If you lost the confirmation, check **Saved decisions**
first. Repeating an approval with the same inputs retrieves the original
decision. A different choice reports a conflict and leaves the file unchanged.

## Review the exact assignments

```sh
python -m planner.day cases/hall-repair.json --absent 11 --recover --export option 1 local/hall-plan.json
python -m planner.day cases/hall-repair.json --absent 11 --check local/hall-plan.json
```

The export contains the selected assignments and any uncovered visit
IDs. Option numbers start at 1. Check that the proposal moves only P1.
The [checker](check-schedule.md) accepts the same format for a manually
prepared proposal.

## Save and reopen

```sh
python -m planner.day cases/hall-repair.json --absent 11 --approve local/hall-plan.json local/hall.json
python -m planner.day local/hall.json --reopen
```

Approval uses the day, disruption and proposal supplied to that command.
It runs the checker again before writing. It never reruns the search to
replace a choice that no longer fits. Reopening checks the recorded facts
and shows every visit alongside its original assignment.

```text
Visit | Site | Before -> After
P1 | Hall | Tech 11 13:00-13:30 -> Tech 33 13:10-13:40
P2 | Shop | Tech 22 12:20-12:50 -> Tech 22 12:20-12:50
P3 | Pool | Tech 22 13:40-14:10 -> Tech 22 13:40-14:10
P4 | Gate | Tech 33 14:00-14:20 -> Tech 33 14:00-14:20
```

Try a rejection with the [Market proposal](check-schedule.md). It fits
when V101 ends at 13:00. At 13:01 the drive puts the technician at the
Clinic one minute late. This command exits with 1 and saves nothing.

```sh
python -m planner.day cases/team-day.json --overrun V101 13:01 --approve cases/move-market.json local/too-late.json
```

## Retry after a restart

Use **one decision path per simulated incident**. Anyone working on the
same incident should use that path, including after a restart. Separate
paths let you try independent simulations with the same starting day.

Suppose the application closed before you saw the result of the Hall
approval. Repeat the approval command. Then try the other valid option
at the same decision path.

```sh
python -m planner.day cases/hall-repair.json --absent 11 --approve local/hall-plan.json local/hall.json
python -m planner.day cases/hall-repair.json --absent 11 --recover --export option 2 local/alternative.json
python -m planner.day cases/hall-repair.json --absent 11 --approve local/alternative.json local/hall.json
python -m planner.day local/hall.json --reopen
```

| Result | What happened |
| --- | --- |
| Reused simulated approval | The first command returns the saved choice and original approval time. |
| Approval conflict | The third command exits with 1. Option 2 would move the Hall repair to 22 and delay the Pool visit. |
| Reopened simulated approval | The last command shows that 33 still has the Hall visit at 13:10. The Pool visit stays at 13:40. |

Every attempt must pass the independent check with its own allowances
and acknowledgments. If the path is taken, the application also checks
the stored decision. It compares the original schedule, disruption,
assignments, uncovered visits and authorized minutes per technician.
Changing even an unused travel time changes the original schedule.
Reordering rows, changing JSON formatting or explicitly allowing zero
minutes in place of the default zero makes no difference.

When two processes approve simultaneously, the first to publish the
file wins. The other sees either a match or a conflict. An unreadable
or invalid decision cannot be reused. No attempt replaces a saved file.

## Keep uncovered visits visible

When technician 38 is absent, five appointments fit and the Market
visit V301 still needs a new time. To approve the covered work, name
each outstanding ID once with `--reschedule`. Omitting one or adding
an unrelated visit stops approval.

```sh
python -m planner.day cases/team-day.json --absent 38 --approve cases/market-uncovered.json local/partial.json --reschedule V301
python -m planner.day local/partial.json --reopen
```

The decision stays **PARTIAL**. V301 remains on the list for follow-up.
The simulation makes no replacement booking.

## Authorize overtime

In the [late repairs example](overtime.md), export the first conditional
request. This command exits with 1 even on a successful export because
the regular shifts leave two visits uncovered.

```sh
python -m planner.day cases/late-repairs.json --absent 7 --recover --consider-overtime 42 10 --consider-overtime 56 15 --export request 1 local/late-plan.json
```

Review the two return trips. Technician 42 needs five minutes and 56
needs twelve. Supply those allowances separately during approval.
Neither a comparison limit nor a previous check carries over.

```sh
python -m planner.day cases/late-repairs.json --absent 7 --approve local/late-plan.json local/late.json --authorize-overtime 42 5 --authorize-overtime 56 12
python -m planner.day local/late.json --reopen
```

Reducing either allowance by one minute would fail the check. The saved
view shows the actual return time, minutes needed and minutes authorized
for each working technician.

## What the file preserves

The versioned JSON contains the approval time in UTC, the entire original
day, the disruption, the approved assignments and uncovered IDs, the
separate overtime allowances and the visits acknowledged for rescheduling.
Reopening uses that snapshot even if the original files change or move.

Use a trusted local filesystem that supports hard links. The application
writes and flushes a temporary file in the destination directory, then
links it to the requested name only if that name is free. Keep the
decision at its original path. Moving or removing it frees that path.
The files are editable and carry no proof of authorship.

Proposal exports contain no revision of the original day. Before the
first approval, a change to the inputs that leaves the proposal feasible
can pass the check. Review the current day and disruption before approving.
Reopening checks the saved inputs only.

Successful approval, matching retries and reopening exit with 0, including
an explicitly acknowledged partial decision. A rejection, a conflict or
an export to an existing path exits with 1. Invalid inputs and other file
errors exit with 2.
