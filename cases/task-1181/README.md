# Can anyone still cover Task 1181?

At 12:40 a dispatcher needs a replacement for a **91-minute visit**.
The customer is available until **16:00**. The three qualified technicians
finish their shifts at **15:30**.

## Make the call

First, look at the time each technician finishes with the customer.
Then check when they can get back.

| Technician | Drive out | At customer | Drive back | Back at base | Shift impact |
| --- | ---: | --- | ---: | --- | --- |
| 593 | 39 min | 13:19–14:50 | 39 min | **15:29** | 1 min spare |
| 68 | 41 min | 13:21–14:52 | 41 min | 15:33 | 3 min over |
| 558 | 73 min | 13:53–15:24 | 73 min | 16:37 | 67 min over |

**593 is the only option within the shift.** The round trip and the job
take 169 minutes. At 12:40 there are 170 minutes left.

## Change the departure

Run these commands from the repository root with Python 3.10 or later.

```sh
python scripts/verify_case.py --depart 12:41
python scripts/verify_case.py --depart 12:42
```

At **12:41** technician 593 returns exactly at shift end. At **12:42**
nobody fits. A dispatcher would need to reconsider the appointment or
seek overtime approval. The example makes no assignment.

## What is simulated?

The assigned technician becomes unavailable. Each replacement is free at
their own starting point, travels directly to the job and returns to that
same point. There are no other stops or delays. The entire visit must
fit inside the customer window. Returning exactly at shift end is allowed.
No overtime has been approved.

## Source

Mette Gamst and David Pisinger (2023),
[Data and results for the paper “Decision Support for the Technician Routing and Scheduling Problem”](https://doi.org/10.5281/zenodo.7904015),
Zenodo, v1, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The [study](https://doi.org/10.1002/net.22188) describes the scheduling problem.

The [extract](evidence.json) keeps selected fields from `TDCData.txt`
for 26 February 2020. Task 1181 lists 132 candidate IDs. Of the 66
marked `investment option false`, three list the exact skill `64K/APL`.
The extract keeps their shifts and both directions of travel, shortens
timestamps to hours and minutes, and omits unrelated records. The
departure choices and conclusions above are specific to this simulation.

### Verify against the original archive

Download `TDCData_instance.zip` from the [dataset record](https://zenodo.org/records/7904015)
and keep it outside the checkout. Pass its local path to the source checker.

```sh
python scripts/verify_source.py ../TDCData_instance.zip
```

The checker verifies the archive SHA-256, rebuilds the extract in memory
and compares every field. The regular tests run without the archive.
