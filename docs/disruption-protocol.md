# Can the planner recover unfamiliar schedules?

**Protocol only.** These are new simulations with expected answers.
There are no measured outcomes here. The two questions have separate
inputs and scores.

| Question | Inputs | Comparison |
| --- | --- | --- |
| Can a change save more appointments than keeping the original bookings? | [Five absences and five overruns across four team days](../evaluation/disruptions-v1/schedules.json) | Recovery versus keeping feasible bookings, ten attempts each |
| Does the reader identify who is unavailable, or ask for help when needed? | [Ten updates for one alarm repair](../evaluation/disruptions-v1/reports.json) | The existing rules, ten attempts. Compare review load with sending all ten to a dispatcher. |

The cases were written after the [target revision](https://github.com/NkToGo/field-service-schedule-recovery/commit/eb5b6281f3d72103aa981605b71239de7241f9e8).
The planner and reader were developed without these cases. They use different
days, visits and messages from the [small timetable tests](recovery-verification.md)
and [pump report comparison](report-results.md). Case design drew on the
known scheduling rules and reader behavior. Several cases share a starting
day. These public examples can test the frozen revision once as new
inputs. Later use is regression testing. They cannot establish field
performance, agent accuracy or end-to-end recovery from free text.

## Check the frozen material offline

From the repository root with Python 3.10 or later, run

```sh
python -m evaluation.disruptions --check-methods
```

Expect ten incidents, ten reports and **30 planned attempts**. The
[verifier](../evaluation/disruptions.py) reads files and checks the
schedule key by [independent enumeration](../scripts/recovery_reference.py).
It runs no planner, baseline or reader and writes no trial record.

The [fingerprint](../evaluation/disruptions-v1/inputs.sha256) covers
this protocol, the verifier, the reference calculation, the
[condition](../evaluation/disruptions-v1/condition.json), both input
files and the [answer key](../evaluation/disruptions-v1/answers.json).
In the verifier's `MATERIAL` order, concatenate each UTF-8 path, a zero
byte and the binary SHA-256 digest of its file with CRLF normalized to LF.
Hash the concatenation with SHA-256. The condition pins the existing
method sources in `METHODS` order by the same procedure. The retain
baseline is specified below. Record its implementation with the runner
before measurement. Omit `--check-methods` to inspect the
material alone on a later checkout. Both checks must pass before measurement.

## Schedule comparison

Reset to the specified day for each attempt. Supply only the day, one
absence or new finish, and the overtime limits under consideration.
Convert technician keys to integers and an overrun pair to a tuple.
A limit permits comparison only. No overtime is authorized.

- **Retain** allows dropping a flexible visit. Every retained visit keeps
  its technician and start. Try every subset, preserving all locks and
  work in progress. Mark the other visits uncovered. Use the independent
  [schedule check](check-schedule.md) with zero allowances. Choose the
  feasible subset with the fewest gaps, breaking ties by the alphabetically
  sorted list of uncovered IDs. If none fits, report the issues for fixed
  work alone. This baseline never asks for overtime.
- **Recover** calls `planner.day.recovery.recover` once with the same
  facts. Keep the ordered [regular options](recovery.md), fixed conflicts
  and ordered [overtime requests](overtime.md). Count only the first
  regular option toward ordinary coverage.

Score **exact cases out of ten for each method** against its own key.
For retain, require exactly `retain_gaps` and unchanged assignments for
all other visits. A null value means blocked. For recovery, require all
regular options and requests in order, including every stop
`[technician, visit, HH:MM]`, sorted uncovered IDs and positive minutes
requested per technician. Order stops by technician number then start.
Both methods must match all fixed conflicts as an unordered collection
of `[technician, visit, code]` triples. A null visit means depot return.

Recheck every proposal against the original inputs. Require each visit
exactly once, including explicit gaps, and zero recorded authorization.
Regular options must pass without allowances. A request must fail only
for its stated overtime, fit the declared limits and pass with exactly
those minutes. An invalid recommendation scores zero for that case,
even if another option would work.

Report complete, partial and blocked cases separately. Show visit counts
and IDs kept or left open, every impossible fixed commitment, omitted
or spurious conflicts and avoidable losses against the best feasible
coverage. An accurately reported gap or block can earn full credit.
A block has no usable regular schedule. Do not count it as zero visits
served. Compare the number of visits kept on paired, valid regular
plans only, with the denominator and every excluded pair shown. Report
conditional gains and required minutes separately. Claim an improvement
only on this set if both methods match all ten of their respective keys
and recovery loses no regular coverage and gains visits on at least one pair.

### Why these answers

The key was written independently of the production search. Enumeration
checks the original days, ranked stops, uncovered work and requests.
Baseline gaps and conflict reasons were derived by hand.

| Cases | Decisive constraint |
| --- | --- |
| S01–S02 | Only 73 can take Q1 from 61. That moves Q2 to 89, who finishes at 08:42 and reaches Q3 exactly ten minutes later. If 89 is absent instead, Q3 cannot move. |
| S03–S05 | A 10:15 finish shifts K2 by two minutes. Sending 78 shifts it by three. At 10:25 only 78 can take K2. At 10:26 the ten-minute drive makes locked K3 unreachable at 10:35. |
| S06–S07 | The earliest returns for H2 and H3 are 15:55 and 16:13, three and seven minutes late. A two-minute cap on 82 rules out H2 even if 76 still has seven minutes. |
| S08 | Technician 126 can cover F4 and reach F3 at 16:48. Nobody remaining has the scale skill for F2. |
| S09–S10 | Leaving the Forge at 16:48 gives a 17:01 return, six minutes late. At 16:51 the return is nine minutes late and F1 has already missed its 16:50 customer cutoff. |

## Reading reports

Use a fresh `Briefing` for the supplied alarm visit and pass only
`Briefing.inputs(lines)` to [the rules](../evaluation/rules.py).
Use [the existing grader](../evaluation/protocol.py) with `method="rules"`.
The task concerns availability for a single visit. A delay specifies
the earliest departure. It provides no finish time for a team visit.
Never feed a predicted change into the schedule cases.

Score **fully correct reports out of ten**. Require the exact action,
technician and time or referral reason, plus all and only the decisive
one-based evidence lines in any order. The key has three absences,
three delays and four referrals. A missing or unknown ID, uncertainty
or conflicting updates without a correction each require clarification.
An explicit correction wins. In T06 the first line identifies the subject
and the second corrects their availability. In T10 the update supplies
both. Identify the affected technician even if they lack the alarm skill.

Show the expected and returned decisions side by side. Count correct
and missed referrals out of four, unnecessary referrals out of six,
wrong changes, wrong reasons, evidence errors, invalid outputs and
failures. Keep overlapping errors visible. Count a concrete change in
place of a required referral as a missed referral. Compare the number
requiring manual review (all referrals, failures, invalid outputs and
missing results) with ten for universal review. That policy proposes no
changes and receives no interpretation score. Report fewer reviews
without interpretation errors on automatic proposals only if every
concrete proposal is fully correct and review falls below ten.

## Attempts and failure handling

1. Before execution, verify both fingerprints and reserve all 30 slots
   in order. Alternate retain first on odd schedule IDs and recover first
   on even ones. Then read T01 through T10 in order. Keep the answers,
   case IDs, other cases and earlier outcomes out of method inputs.
2. Run offline, serially, once per slot, with no model or external
   requests. Use a monotonic clock, ten seconds per slot including input
   preparation and checks, 300 seconds overall from the first start.
   No warmup, retries, replacements, tuning or fallback.
3. Save the frozen fingerprints, code and runner revisions, runtime,
   slot order and start before execution. Preserve each attempt and
   elapsed time immediately, including failures. Keep the original
   record under ignored `runs/`. Separate observed output from scoring.
4. An exception, timeout, invalid or missing output scores zero. Continue
   after an isolated failure. Stop on material drift, loss of recording,
   interruption or overall timeout. Mark interrupted and unstarted slots
   explicitly, score them zero and keep every denominator fixed. Publish
   every case, including unresolved ones. Changed conditions require a
   separate evaluation.
