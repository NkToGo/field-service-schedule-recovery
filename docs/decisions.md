# Approve a simulated recovery

A dispatcher has chosen the first [Hall repair option](recovery.md).
Technician 33 can take the job at 13:10 and keep the locked 14:00
appointment. Save that choice so the next dispatcher can see the full
schedule, including the visits that stayed put.

Run these examples from the repository root with Python 3.10 or later.
The commands create files under `local/`, which Git ignores. Use fresh
filenames when repeating a simulation. No command sends messages,
dispatches technicians or changes payroll.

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
links it to the requested name only if that name is free. The filename
identifies one decision. Separate filenames are independent. The files
are editable and carry no proof of authorship. Reopening establishes
feasibility against the saved inputs only.

Successful approval and reopening exit with 0, including an explicitly
acknowledged partial decision. A rejected decision or an existing output
path exits with 1. Invalid inputs and other file errors exit with 2.
