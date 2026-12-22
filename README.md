# Field Service Schedule Recovery

A technician drops out at lunchtime. Who can still reach the customer,
finish the job and get back before the shift ends?

> [!TIP]
> **[Try the one-minute dispatch decision](cases/task-1181/README.md)**
>
> Three technicians have the right qualification. See what happens if they
> leave at 12:40, 12:41 or 12:42.

## Compare replacements offline

The one-visit planner checks skills, free time, shifts, the customer window
and both drives. It shows when each technician can leave and explains
who cannot cover the visit. It makes no assignment and approves no overtime.

Try a **simulated pump repair** from the repository root with Python 3.10
or later. No packages, accounts or model downloads are required.

```sh
python -m planner cases/pump-repair.json
python -m planner cases/pump-repair.json --earliest 12:56
```

The nearest qualified technician would need **10 minutes of overtime**.
Two others can cover the job. At 12:56 the last option has just closed.
[See the departure ranges and try your own simulation](docs/planner.md).

## Check the reference case and run the tests

[Task 1181](cases/task-1181/README.md#source) uses published scheduling
data and a simulated absence. Its independent calculation shows why only
technician 593 can leave at 12:40 and return by 15:30.

```sh
python scripts/verify_case.py
python scripts/verify_case.py --depart 12:42
python -m unittest discover -s tests -v
```

Use `python3` if that is the Python command on your system.
The [roadmap](docs/roadmap.md) covers the dispatch board, multi-visit
scheduling and optional local AI assistant.
