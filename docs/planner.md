# Who can cover the pump repair?

The [simulated visit](../cases/pump-repair.json) takes 45 minutes. The
customer can admit a technician at 13:00 and needs the work finished by
14:00. At 12:40, technician 21 is just five minutes away. Arriving early
means waiting until 13:00. The work ends at 13:45 and the 25-minute drive
back would put 21 **ten minutes past shift end**.

Run the comparison from the repository root with Python 3.10 or later.

```sh
python -m planner cases/pump-repair.json
python -m planner cases/pump-repair.json --earliest 12:55
python -m planner cases/pump-repair.json --earliest 12:56
```

| Technician | Possible departures | What sets the limit? |
| --- | --- | --- |
| 34 | 12:40–12:45 | Leaving at 12:45 still allows a 13:00 start and a 14:00 return, exactly at shift end. |
| 57 | 12:50–12:55 | Free from 12:50. Leaving at 12:55 gives a 13:15 start and a 14:00 finish, exactly at closing. |

Technician 62 lacks the pump skill and 85 has no free time. At **12:56**
the earliest finish for 57 is 14:01. Nobody fits. No assignment, overtime
approval or message follows from any result.

## Read the interactive timeline

Run `python -m planner.timeline`. The planner calculates both built-in
simulations for every minute from 12:40 through 13:10 when it builds the
page. Drag the slider or use the arrow keys to change the earliest
departure. The time scale stays fixed within each simulation.

Select a row to inspect the first trip the technician could attempt.
For example, technician 57 must wait until 12:50 to leave. Technician 21
can leave immediately but has to wait at the customer. Red shows where
a trip crosses a limit. The details list the exact times and any missed
deadlines. Technicians without the skill or any free time have no trip.

The timeline covers two visits in separate simulations, each with at most
one free period per technician. Use the command line for other inputs,
including multiple free periods. [Task 1181](../cases/task-1181/README.md#source)
uses the published extract with simulated availability throughout each shift.

## Try a different visit

Copy the JSON file to a local path, edit the simulated values and pass
the new file to `python -m planner`. All fields are required. Use one
local day and 24-hour `HH:MM` times from `00:00` to `23:59`. Each time
period is a pair `[start, end]` with the end later than the start.

| Visit field | Meaning |
| --- | --- |
| `earliest_departure` | Nobody can leave before this time. `--earliest` changes it for one run. |
| `required_skill` | One nonempty, case-sensitive skill name. |
| `duration_minutes` | Positive whole minutes of uninterrupted work. |
| `customer_window` | The whole service must fit here. Travel may happen outside it. |
| `technicians` | Array of candidates. An empty list gives no options. |

| Field per technician | Meaning |
| --- | --- |
| `id` | Unique nonnegative integer. |
| `skills` | Array of exact skill names. Use `[]` for no skills. |
| `shift` | Working period. A return exactly at the end is allowed. |
| `availability` | Array of free periods inside the shift. Use `[]` for unavailable. Adjacent periods join. Overlaps are invalid. |
| `outbound_minutes` and `return_minutes` | Separate nonnegative whole minutes from the starting point to the customer and back. |

Unknown or duplicate JSON fields and invalid records stop the command
with exit code 2. A valid comparison exits with 0 even when nobody fits.

## How to read the comparison

**Nearest qualified** considers only the exact skill and the shortest
outbound drive. The lowest ID breaks a tie. The planner checks that
technician and every other candidate against the same constraints.

The drive out, any waiting, the visit and the return must fit in one
continuous free period. The planner tries the earliest departure in each
period. With fixed travel times, leaving later cannot fix a missed deadline.
If the trip fits, it works backwards from the customer deadline and the
latest possible return to find the last departure.

Each row covers every departure minute in its range, including both ends.
Arrival, service and return times use the first departure in that row.
Rows sort by return time, then ID. A technician can have several rows.
For each excluded technician the planner explains the missing skill,
lack of free time or missed deadlines.

Python callers can pass the decoded object to `planner.plan(data)`.
The result includes `nearest_qualified`, feasible `options` and `excluded`
reasons by technician ID. The `attempts` mapping also preserves the first
trip in each free period considered, including trips that miss deadlines.
Times are integer minutes after midnight. Invalid data raises `ValueError`.
The planner only compares direct trips for one visit.
