# What happens to the rest of the day?

At 12:40, technician 14 is repairing a pump at the Mill. Technician 27
is at the depot and 38 starts at 13:00. The [simulated schedule](../cases/team-day.json)
has six visits, including a locked 13:15 appointment at the Clinic.
The forecast keeps the original technician and visit order so a dispatcher
can see where the plan breaks before deciding what to move.

## Read the dispatch board

Run `python -m planner.board` from the repository root with Python 3.10
or later. The board opens **Team day** with the original assignments in
`cases/team-day.json`. The planner calculates forecasts and checks recovery
options when building the page. The clock stays at 12:40. Switching days
or choosing **Reset** clears the disruption and any preview. Saved
[local decisions](decisions.md#approve-on-the-board) remain on disk.

Choose **Start walkthrough** for [three guided cases](../README.md#try-the-walkthrough)
using the bundled examples. Use **Tab** to move between controls and
**Enter** or **Space** to choose. **Back** keeps your last selection.
Select a pin or visit to inspect it, then use **Back to walkthrough**
in the details panel. **Escape** exits without saving. The walkthrough
needs both examples and their matching visits and recovery options.

| Choose | What to check |
| --- | --- |
| **Absence** | Technician 27's route disappears. The School and Mill need cover. Select the Mill to see the lock conflict. Switch to 38 to uncover just the Market visit at 13:20. Technician 14 is already working and cannot be taken off the job. |
| **Overrun** | Start with five extra minutes at the Mill. Press **+** once to see the Clinic miss its locked start while service still fits the customer window. |
| **30** extra minutes | Select each visit in the forecast to compare service times with the original plan. Check the return to the depot at 15:20, five minutes after shift end. No overtime is approved. |

At the Mill the overrun field accepts 1 to 664 whole minutes, covering
every later finish from 12:56 through 23:59. In [Hall repair](recovery.md)
the Shop repair can run 1 to 669 extra minutes. An invalid entry leaves
the last valid result visible with a warning. A time marked `+1d` falls on the next day.
Scroll a long timeline horizontally to reach the later stops.

- Select a technician number at a site or a visit on the schedule.
  When one technician has both Market visits, select a start time instead.
  The map highlights that route and the details show the customer
  window, required skill, commitment and time to the next stop.
  The Mill and Market each have two visits. The map is schematic.
  Arrows show travel direction. Distances have no geographic meaning.
- Check the technician's skills, current location, shift and return time
  in the schedule. The solid block marks work in progress. Stripes
  show driving, including the trip back to the depot. On phones the
  schedule lists visits and drives in order.
- **Route service left** counts the technician's remaining service
  across all visits from 12:40. For technician 14 that is 15 minutes
  at the Mill, 30 at the Clinic and 45 at the Market. Travel and waiting
  are separate.
- Use **Tab** or **Shift+Tab** to move between controls and **Enter**
  or **Space** to select. The previous and next buttons step through
  visits in technician and start order. On narrow screens, use **Show
  on map** or **Show in schedule** to return to the selected visit.
- An exclamation mark flags uncovered work, a missed lock or service
  past a customer window. Dashed visits show the original times of
  uncovered work. An absent technician has no forecast drives or return.
- In a preview, an arrow marks a proposed change. Select that visit to
  compare its original and proposed technician and start. **Show forecast**
  returns to the same disruption with the original assignments.
- In local mode, a check mark identifies an approved change. A partial
  approval leaves uncovered work visible for follow-up.
  [Open a saved decision](decisions.md#reopen-on-the-board) to compare
  the two schedules after a restart.

## Forecast a disruption

Run these commands from the same directory to check the original day,
a 30-minute overrun and an absence against the command-line forecast.

```sh
python -m planner.day cases/team-day.json
python -m planner.day cases/team-day.json --overrun V101 13:25
python -m planner.day cases/team-day.json --absent 27
```

## Follow technician 14

The Mill repair was due to finish at 12:55. The 15-minute drive to the
Clinic leaves five minutes to spare. A **13:00** finish still works.
At **13:01** the locked start slips by one minute even though service
can still finish within the customer window.

With a **13:25** finish, keeping the route would have these consequences.

| Stop | Planned | Forecast | Consequence |
| --- | --- | --- | --- |
| V101 at Mill | 12:15–12:55 | 12:15–13:25 | Service runs 5 minutes past the customer window. |
| V102 at Clinic | 13:15–13:45 | 13:40–14:10 | The locked start slips by 25 minutes. Service ends 10 minutes past closing. |
| V103 at Market | 14:00–14:45 | 14:20–15:05 | The 10-minute drive leaves a 20-minute start delay. Service ends 5 minutes past closing. |
| Return to Depot | 15:00 | 15:20 | After the 15-minute drive, technician 14 returns 5 minutes past shift end. |

A **lock** fixes both the technician and the planned service start.
`LOCK CONFLICT` means the original commitment cannot be met on this
route. The forecast continues through the remaining visits to expose
the consequences. It grants no permission to move a lock, work late or
change a booking.

## Try an absence

Run the third command to take 27 out of service for the rest of the day.
V201 at the School needs cover. V202 at the Mill is also uncovered and
its lock remains visible. Both visits retain their original assignments
and times. The other technicians keep their routes.

Each command starts from the original file. Choose at most one disruption.
An absence applies to a technician with no work in progress. An overrun
replaces the expected finish of a visit already underway with a later
time on the same day. Interrupting active service, rerouting visits and
approving changes are outside this forecast.

To try a different technician or service time, [find recovery options](recovery.md)
or [check a separate proposal](check-schedule.md) against the original day
and disruption.

## Supply a team schedule

Use one local day, one team and a shared return depot. All fields are
required. Enter times as `HH:MM` from `00:00` to `23:59`. A shift or
customer window is a pair of times with the end later than the start.
Finishing or returning exactly at the relevant cutoff is allowed.

| Field | Meaning |
| --- | --- |
| `now` | Time of the snapshot. Include only work in progress and upcoming visits. |
| `depot` | Location all working technicians must reach by shift end. |
| `technicians` | At least one team member. Each has a unique nonnegative integer `id`, a list of `skills`, a `shift` ending after `now` and a `location`. |
| `visits` | Each has a unique text `id`, `location`, one exact `required_skill`, positive whole `duration_minutes`, `customer_window`, assigned `technician` ID, planned `start` and boolean `locked`. |
| `travel_minutes` | One row per named location including the depot. Each row gives the direct minutes to every location, with zero on the diagonal. |

- Location names, visit IDs and skills are case-sensitive. Give both
  directions explicitly. The Mill to Clinic trip takes 15 minutes while
  the reverse takes 22. Use whole minutes from 0 to 1,439 per leg.
- Technicians are at known sites. A free technician can depart at the
  later of `now` and shift start. Include the drive back even for someone
  who has no visits left. Travel already underway and past visits are
  outside the snapshot.
- A visit starting before `now` and finishing later is in progress.
  It must be locked at the technician's current location. Count only the
  remaining work before departure. A visit starting exactly at `now`
  is upcoming. A visit ending at `now` is complete and must be omitted.
- The original schedule must fit skills, shifts, travel and customer
  windows. A technician serves one visit at a time in planned start order.
  A forecast starts the next visit at the later of arrival and the original
  start. Waiting can absorb earlier delays. Shift overrun includes the
  final drive back.

Invalid input, including unknown or duplicate JSON fields, exits with
code 2 before printing a schedule. A valid forecast exits with 0 even
when it exposes a conflict.

For Python callers, `planner.day.parse_day(data)` builds an immutable
snapshot from a decoded object. Pass it to `planner.day.forecast(day)`,
`forecast(day, absent=27)` or `forecast(day, overrun=("V101", "13:25"))`.
Routes sort by technician ID. Each projected visit references the original
visit. Times are integer minutes after midnight. An absent technician
has no departure or return time and uncovered visits have no projected
times. Invalid data raises `ValueError`.
