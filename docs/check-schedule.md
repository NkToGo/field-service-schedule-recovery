# Can the team keep the proposed appointments?

The [team day](team-day.md) forecast shows the effect of keeping the
original route. Use `--check` to test a specific alternative. The checker
compares proposed starts directly with the original commitments, the
disruption and the time needed to reach each site. It never shifts a
start to make the proposal fit.

## Try a one-minute difference

The [Market proposal](../cases/move-market.json) moves V103 from
technician 14 at 14:00 to technician 38 at 14:15. Technician 38 already
has a visit at the Market ending at 13:50. The 45-minute repair ends
exactly at 15:00, when the customer window closes.

Run these examples from the repository root with Python 3.10 or later.
The second and third commands intentionally exit with code 1.

```sh
python -m planner.day cases/team-day.json --overrun V101 13:00 --check cases/move-market.json
python -m planner.day cases/team-day.json --overrun V101 13:01 --check cases/move-market.json
python -m planner.day cases/team-day.json --absent 38 --check cases/market-uncovered.json
```

| Result | What the dispatcher sees |
| --- | --- |
| **Complete** | With a 13:00 finish at the Mill, technician 14 can still drive 15 minutes to the locked 13:15 Clinic visit. All six visits fit. |
| **Infeasible** | With a 13:01 finish, 14 cannot arrive until 13:16. Changing the later Market visit cannot protect the Clinic start. |
| **Partial** | With 38 absent, the [second proposal](../cases/market-uncovered.json) explicitly leaves V301 uncovered. The other five visits fit. |

Only a complete proposal exits with 0. A partial proposal still needs a
decision about uncovered work. A broken lock or other scheduling violation
makes a proposal infeasible even if it also lists uncovered visits.
Invalid inputs exit with 2 before the checker prints a result.

## Write a proposal

Keep the [original day](../cases/team-day.json) unchanged. In a separate
JSON file, include both arrays below. Account for each original visit ID
exactly once across the two arrays.

| Array | Contents |
| --- | --- |
| `assignments` | One object per assigned visit with only `visit` (original ID), `technician` (integer roster ID) and `start` (local `HH:MM`). Include service in progress with its original technician and start. |
| `uncovered` | IDs of visits without an assignment. Use `[]` when every visit has an assignment. |

Missing, repeated or unknown IDs are input errors. The proposal cannot
override skills, windows, durations, locations, locks or overtime limits.
Pass one absence or overrun separately, using the same options as the
forecast. Omit both to check a proposal against the original day.

## What the checker enforces

- Work in progress stays with its technician and occupies them until
  the reported finish. An absence rules out all work for that technician.
- A locked visit must retain its technician and exact start. Leaving
  it uncovered is a conflict. The output marks affected visits with
  `[LOCKED]`, including a lock that travel makes unreachable.
- Each assigned technician needs the exact skill. The entire service
  must fit the customer window. A flexible visit may move earlier if
  the technician can reach it and the new start is still in the future
  or exactly at the snapshot time.
- The checker orders each technician's visits by proposed start.
  It checks the first drive from the current location, then checks each
  gap for overlapping work and the required travel in that direction.
  A free technician can leave at the later of shift start and the snapshot
  time. Reaching a site exactly at the proposed start is allowed.
- The trip back to the depot counts, even when a technician has no visits
  left. A return exactly at shift end needs no overtime.

Overtime defaults to zero. To simulate an existing five-minute allowance
for technician 38, add `--overtime-limit 38 5` to a check. Each limit applies
only to the named technician and must end on the same day. For example,
if 38's shift ended at 15:10, the 15:15 return in the first example would
require all five minutes. An allowance cannot extend a customer window.
This local check grants no approval and saves no changes. To find out
how much time a recovery would need, [compare possible overtime requests](overtime.md).
To save a reviewed proposal, [simulate approval and reopen the decision](decisions.md).

## Check from Python

Pass a validated `Day` from `planner.day.parse_day` and the decoded proposal
to `planner.day.check.check(day, proposal, overrun=("V101", "13:00"))`.
Use `absent=38` for an absence or `overtime={38: 5}` for a simulated
allowance. The result exposes `status`, proposed `changes`, `uncovered`
IDs, `issues` and depot `returns`. For infeasible proposals, resolve the
issues before relying on any return times. Invalid input raises
`ValueError`. The checker neither searches for alternatives nor ranks them.
