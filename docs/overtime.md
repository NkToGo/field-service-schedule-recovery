# Which repairs could overtime save?

At 14:45, technician 7 is absent for the rest of the [simulated
day](../cases/late-repairs.json). Technician 42 is working at the Mill.
Technician 56 has a locked visit at the Clinic. Both can finish their own
work on time, but the Hall and Pool repairs need cover.

Run this from the repository root with Python 3.10 or later.

```sh
python -m planner.day cases/late-repairs.json --absent 7 --recover --consider-overtime 42 10 --consider-overtime 56 15
```

The limits let the planner explore up to ten extra minutes for 42 and
fifteen for 56. Each row is a separate choice.

| Choice | Covered | Extra time for 42 | Extra time for 56 | Left to reschedule |
| --- | ---: | ---: | ---: | --- |
| Regular shifts | 2/4 | 0 | 0 | R1 Hall, R2 Pool |
| Request 1, if approved | 4/4 | 5 min | 12 min | None |
| Request 2, if approved | 3/4 | 5 min | 0 | R2 Pool |

**Hall** — Technician 42 finishes at the Mill at 15:00. A ten-minute
drive puts them at the Hall at 15:10, five minutes earlier than planned
and right at the opening of the customer window. Service ends at 15:40.
The ten-minute drive back puts them at the depot at **15:50**, five
minutes after shift end. Keeping the original 15:15 start would double
the overtime.

**Pool** — Technician 56 finishes at the Clinic at 15:45. The drive
takes fifteen minutes. Service runs from 16:00 to 16:30, exactly the
end of the shift. The return trip takes twelve minutes, so the earliest
return is **16:42**.

## Try the cutoffs

```sh
python -m planner.day cases/late-repairs.json --absent 7 --recover --consider-overtime 42 4
python -m planner.day cases/late-repairs.json --absent 7 --recover --consider-overtime 42 5
python -m planner.day cases/late-repairs.json --overrun R3 15:40 --recover --consider-overtime 42 5
```

Four minutes cannot save either visit. Five minutes would cover the Hall.
The third command starts a separate simulation with everyone present.
The Mill repair now runs until 15:40. The return trip alone blocks the
regular schedule. Five minutes would keep all four original appointments.

All four commands on this page exit with **1**. The exit code reflects
the [regular-shift plan](recovery.md), even if a request would cover
everything. A complete regular plan exits with 0. Invalid inputs exit
with 2. No command sends a request, approves overtime or changes a booking.

## How to read the comparison

- With `--recover`, add `--consider-overtime TECH MINUTES` once for each
  technician you want to consider. Use nonnegative whole minutes. The
  extended shift must end before midnight. An absent technician cannot
  work overtime. Everyone omitted has a limit of zero.
- The planner keeps the regular results visible. It shows requests only
  when they would restore a blocked schedule or cover more visits.
  Compare the net gain against regular option 1. Check both newly
  covered visits and any work displaced by the change.
- For each higher coverage count, the planner minimizes total extra
  minutes across the team. Ties follow the [regular ranking](recovery.md#how-the-planner-chooses).
  Higher coverage appears first. A smaller gain appears only if it
  needs fewer total minutes. The small-day limits still apply.
- The [independent checker](check-schedule.md) checks each request
  without overtime. The only permitted issues are the exact shortfalls
  shown. A second check simulates those minutes alone. Locks, skills,
  travel and customer windows still apply. The separate `--overtime-limit`
  flag is for checking a proposal against an existing allowance.

## Inspect a request in Python

```python
import json
from pathlib import Path
from planner.day import parse_day
from planner.day.check import check
from planner.day.recovery import recover

day = parse_day(json.loads(Path("cases/late-repairs.json").read_text(encoding="utf-8")))
result = recover(day, absent=7, consider_overtime={42: 10, 56: 15})
assert result.options[0].review.uncovered == ("R1", "R2")
request = result.requests[0]
assert request.overtime_needed == {42: 5, 56: 12}
assert request.review.status == "infeasible"

proposal = request.proposal()
assert check(day, proposal, absent=7, overtime={42: 5, 56: 11}).status == "infeasible"
assert check(day, proposal, absent=7, overtime={42: 5, 56: 12}).status == "complete"
```

The proposal carries only assignments and uncovered visits. Its original
review continues to show zero minutes authorized after either simulation.
To record a decision, [review the request and authorize the minutes separately](decisions.md#authorize-overtime).
