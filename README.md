# Field Service Schedule Recovery

A technician drops out at lunchtime. Who can still reach the customer,
finish the job and get back before the shift ends?

> [!TIP]
> **[Try the one-minute dispatch decision](cases/task-1181/README.md)**
>
> Three technicians have the right qualification. See what happens if they
> leave at 12:40, 12:41 or 12:42.

## What it does

Compare the visit and the return trip side by side. At 12:40 all three
technicians can finish the job in the customer's time window. Only
**technician 593** can also get back by 15:30, with one minute to spare.

The example uses [published scheduling data](cases/task-1181/README.md#source).
The absence is simulated. You can change the departure time and run the
checks offline now. The [roadmap](docs/roadmap.md) covers the dispatch
board, scheduling engine and optional local AI assistant.

## Run and test

Use Python 3.10 or later from the repository root. No packages, accounts or
model downloads are required.

```sh
python scripts/verify_case.py
python scripts/verify_case.py --depart 12:42
python -m unittest discover -s tests -v
```

Use `python3` if that is the Python command on your system.
