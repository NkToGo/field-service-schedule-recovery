# Practice the disruption evaluation

Use Python 3.10 or later and Git from the repository root. The simulation
runs offline without a model or server. Start with the [kiosk repair and
gate reports](../evaluation/disruption-practice.json).

```sh
python -m evaluation.disruption_runner practice
```

This creates a new `runs/disruptions-practice-<id>/record.json` and
prints a summary. The path appears first. Practice uses its own inputs
and answers. Its nine attempts do not consume any of the
[frozen evaluation](disruption-protocol.md) attempts.

## Follow the practice results

| Incident | Original bookings only | Recovery |
| --- | --- | --- |
| `cover` | With 4 absent, keep Fuse and Test. | Move Panel to 12. Fan still needs four extra minutes from 8. |
| `lock` | Test is locked to the absent technician 12. | The same lock prevents a regular schedule. |
| `late` | Finishing Fuse at 09:23 means getting back at 09:31, one minute late. | One extra minute for 8 would restore the schedule. |

Both methods should match all three practice answers. Only `cover` has
two regular plans to compare, with two visits retained and three after
recovery. The overtime requests remain hypothetical.

The rules should get two of three gate reports fully right. Look at
`parts`. Line two gives an earliest departure of 09:18. The rules ask
for clarification and cite the unrelated first line as well. This one
zero has two flags, `unnecessary_referral` and `wrong_evidence`.
Practice scores are useful for checking the setup only.

## Inspect a record

Open the printed JSON file. To display just the summary again, replace
`RECORD_PATH` with that file's path. This reads the saved grades without
repeating any attempt or verifying the file's authenticity.

```sh
python -m evaluation.disruption_runner inspect RECORD_PATH
```

- The header identifies the condition, material and source fingerprints,
  target and runner revisions, working tree status, platform, limits and
  reservation time. A practice checkout may have pending changes.
- Each entry in `slots` identifies the case and method. `observed` contains
  the returned decision or schedule. Compare it with the corresponding
  answer by ID. The [grader](../evaluation/disruption_grading.py) records
  the score and overlapping flags separately under `grade`.
- `completed` means a response was obtained and graded. Check the score
  even on completed attempts. Failed, timed out, interrupted and unstarted
  attempts score zero. Missing observations or timings are null.
- `kept` lists visits in regular option one if that option is valid.
  For blocked cases there is no such count. `coverage.paired`
  compares only cases with usable first choices on both sides.
  `coverage.excluded` identifies the others. Never add visits from
  `requests` to regular coverage. Every referral and unresolved reading
  requires manual review.

Run the automated checks, including a full-length rehearsal with substitute
examples, without using any measured attempts.

```sh
python -m unittest discover -s tests -p test_disruption_runner.py
```

## Inspect the completed evaluation

The [measured evaluation](disruption-results.md) is complete. These
commands inspect the published evidence without reserving any attempts.

```sh
python -m evaluation.disruption_runner inspect evaluation/results/disruptions-v1.json
python -m unittest discover -s tests -p test_disruption_results.py
```

The original run used `python -m evaluation.disruption_runner measure`
in a clean checkout after checking the material and method fingerprints.
There is no retry or resume option. A new run cannot replace this evidence.

The [runner](../evaluation/disruption_runner.py) verifies the frozen
material and method sources, reserves `runs/disruptions-v1/` exclusively
and writes all 30 entries before the first attempt. Keep the directory
even after a failure. The reservation is local. Another checkout cannot
detect it.

Each attempt starts a fresh [worker](../evaluation/disruption_worker.py).
Its JSON input contains one method and a single unlabelled example. The
parent keeps the key and independently checks the response. The monotonic
ten-second limit includes saving the start, preparing the input, starting
the worker, checking the answer and grading. The 300-second overall limit
also counts time between attempts.

The runner flushes an `interrupted` entry before each attempt and replaces
the snapshot after it. An isolated error or timeout consumes its slot.
A change to the checked sources, an interruption, a recording failure
or the overall deadline stops execution. Preserve the last intact
`record.json` if a write fails. A leftover `pending.json` may be incomplete.
A nonzero process exit indicates a setup problem or stopped run.
