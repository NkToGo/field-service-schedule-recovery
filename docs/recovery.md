# Who can cover the Hall repair?

At 12:40, technician 11 drops out of the [simulated afternoon](../cases/hall-repair.json).
Technician 22 is finishing a pump repair. Technician 33 starts at 13:00
and has a locked appointment at the Gate at 14:00. Both can repair the
motor at the Hall. Which customer times would have to change?

On the [dispatch board](../README.md#open-the-dispatch-board), select
**Hall repair** and choose **Absence**. The forecast shows the uncovered
Hall visit. Select either option to preview the proposed route and return
time. Select the Pool in **Option 2** to see which other customer would
need a new start. **Show forecast** leaves the preview.

The board shows up to three independently checked options for regular
shifts. **How options rank** explains the order. Previewing a plan
leaves the schedule unchanged. To save a simulated decision, use
[local approval](decisions.md#approve-on-the-board).

To compare the same options in a terminal, run this from the repository
root with Python 3.10 or later.

```sh
python -m planner.day cases/hall-repair.json --absent 11 --recover
```

| Rank | Hall repair | Pool visit | Visits kept | Visits changed | Remaining driving |
| --- | --- | --- | ---: | ---: | ---: |
| 1 | 33 at 13:10 | 22 at 13:40 | 4/4 | 1 | 70 min |
| 2 | 22 at 13:00 | 22 at 13:45 | 4/4 | 2 | 65 min |

**Option 1** changes only the Hall appointment. Technician 33 leaves the
depot at 13:00, reaches the Hall in ten minutes, finishes at 13:40 and
reaches the Gate at 13:55. The 14:00 start holds.

**Option 2** keeps the Hall start at 13:00. Technician 22 leaves the Shop
at 12:50, drives ten minutes and finishes the Hall repair at 13:30. The
15-minute drive to the Pool pushes that start back by five minutes.
The extra customer change puts this option second despite less driving.

To keep a specific choice for review, [export the proposal and simulate
dispatcher approval](decisions.md).

## Try a delay, a coverage gap and a broken commitment

Each command starts from the original schedule. The last two examples
intentionally exit with code 1.

```sh
python -m planner.day cases/hall-repair.json --overrun P2 13:30 --recover
python -m planner.day cases/team-day.json --absent 38 --recover
python -m planner.day cases/team-day.json --overrun V101 13:01 --recover
```

- **Complete** means every visit fits. When P2 runs until 13:30, the
  first option delays the Pool visit to 13:50 and keeps the same crew.
- **Partial** means the best coverage still leaves work uncovered.
  With 38 absent, five visits fit. V301 needs a separate decision.
  Technician 27 lacks the motor skill. Technician 14's locked Clinic
  visit from 13:15 to 13:45 leaves only 15 minutes on either side in
  the Market's 13:00–14:00 window. The repair needs 30 minutes.
- **Blocked** means no regular-shift plan satisfies all fixed commitments.
  Leaving the Mill at 13:01 puts 14 at the Clinic at 13:16, one minute
  late. The planner offers no schedule. It shows the checker’s findings
  for locked and in-progress work alone to help investigate the conflict.

Complete results exit with 0. Invalid inputs and days outside the search
limits exit with 2. A simulation never assigns work, contacts customers
or approves overtime.

## How the planner chooses

Use the [team-day input format](team-day.md) with one absence or one
overrun. Recovery accepts at most **four technicians and eight visits,
including at most four flexible visits**. These bounds keep the search
small enough to examine all eligible allocations offline. Larger days
are rejected in full. Recovery uses regular shifts by default. To see
whether extra time would save a visit, [compare overtime requests](overtime.md).

Work in progress keeps its technician, location and start, with any
reported overrun included. Locked appointments must keep both technician
and start. Among plans meeting those requirements, compare in this order.

1. Keep the most visits. Count work in progress in the total. Show every
   uncovered visit explicitly.
2. Change the fewest covered visits. A different technician, a different
   start or both count as one change for that visit.
3. Minimize the sum of absolute start-time changes in minutes. Earlier
   and later moves have equal weight.
4. Minimize remaining drive minutes across the team, including returns to
   the depot. Waiting and service time do not count as driving.
5. Break exact ties by comparing the ordered stops, one at a time, by
   technician number, visit ID and start. List technicians in numeric
   order and their stops in time order.

The planner returns up to three regular-shift options at the highest coverage. Each
uses a distinct allocation of visits to technicians or to the uncovered
list. For each allocation it keeps the best order and timing.

For each technician, the search tries eligible flexible visits in all
orders around fixed appointments. It considers whole-minute starts.
For a given sequence at the same site, an earlier finish with an equal
or better score can wait and make every connection a later finish can.
The search keeps later finishes only when they improve the score.
It then combines compatible routes and runs every recommendation through
the [independent checker](check-schedule.md) before displaying it.

The checker tests whether a proposal fits. To test whether the planner
missed a better one, [compare it with every timetable on small examples](recovery-verification.md).

## Use the results in Python

```python
import json
from pathlib import Path
from planner.day import parse_day
from planner.day.recovery import recover

day = parse_day(json.loads(Path("cases/hall-repair.json").read_text(encoding="utf-8")))
result = recover(day, absent=11)
for option in result.options:
    print(option.review.status, option.plan.drive_minutes, option.proposal())
for conflict in result.conflicts:
    print(conflict.visit, conflict.detail)
```

`option.proposal()` returns a fresh object in the checker's input format.
The original schedule, disruption and authorization remain separate.
