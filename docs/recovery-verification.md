# Did the planner miss a better schedule?

The [recovery planner](recovery.md) matched an independent calculation
in **219 simulated scenarios**. The comparison covered the ordered list
of regular options, the conflicts when no regular option fit and the
[overtime requests](overtime.md) that would improve coverage.

Run the comparison offline from the repository root with Python 3.10
or later.

```sh
python -m unittest discover -s tests -p test_exhaustive_recovery.py -v
```

The command runs five test groups. A successful run ends with `OK`.
The tests also check the number of scenarios and combinations in each
group. The full regression suite runs the same comparison.

| Test group | Scenarios | Combinations examined |
| --- | ---: | ---: |
| Absence with different skills, sites, shifts, drives and overtime limits | 96 | 42,336 |
| Overrun with different finishes, locks, drives, shifts and overtime limits | 112 | 99,792 |
| Four technicians and eight visits, including a tie and an absence affecting two locks | 2 | 4,802 |
| Only technician absent | 1 | 1 |
| [Hall](../cases/hall-repair.json), [late repairs](../cases/late-repairs.json) and [team day](../cases/team-day.json) | 8 | 706,045 |
| **Total** | **219** | **852,976** |

A scenario includes the original schedule, one disruption and the
overtime limits under consideration. A combination is one choice of
technician and start time or no cover for each flexible visit. The
count includes infeasible combinations and repeats across scenarios.

## What the calculation checks

The [reference calculation](../scripts/recovery_reference.py) reads
the raw schedule without importing the planner or its checker. For each
flexible visit it tries every available technician with the skill and
every whole-minute start that fits the customer window from the snapshot
onward. It also tries leaving that visit uncovered. Locked work keeps
its technician and start.

For example, the tie case has three remaining technicians and two
possible start minutes per flexible visit. Including the uncovered
choice gives seven choices per visit, or **7 × 7 × 7 × 7 = 2,401**
combinations. All three technicians have a locked stop at 12:03.
The third repair must move to 12:04. Several allocations have identical
costs, so the exact order of the first three matters.

The reference builds whole timetables, checks travel in each direction
used and includes the depot return even for idle staff. It sorts feasible
timetables by total extra minutes, then coverage and the regular ranking.
Starting with zero overtime, it records each increase in coverage as
extra minutes rise. This checks the minimum time for each reported gain
independently of the planner's route search.

The [tests](../tests/test_exhaustive_recovery.py) compare assignments,
start times, uncovered visits, changes, driving, return times and each
technician's extra minutes. They check the affected visit, technician
and reason for fixed conflicts. Considering overtime must leave the
regular result unchanged and grant zero minutes of approval.

Regular shifts covered every visit in **82** scenarios. In **78** they
left work uncovered. In **59** they could not meet all fixed commitments.
Across those last two groups, **25** scenarios had at least one useful
overtime request.

Enumeration is exhaustive within these examples. The number of
combinations grows with every additional visit and possible start.
The results establish agreement on these inputs only. They do not measure
performance on unseen disruptions or the outcome of an actual dispatch.
