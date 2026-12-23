# Run the local report comparison

The [protocol](report-comparison.md) defines the two readers, the scoring
rules and the limits. The runner works on simulations. It cannot change
a schedule or contact anyone.

The measured comparison is complete. [Review the paired results](report-results.md)
to check the scores offline without launching another run.

## Check the runner without a model

From a Git checkout with Python 3.10 or later, run the preflight and the
scripted tests. They exercise a separate lift repair, including a full
schedule of substitute reports, without using any measured slots.

```sh
python -m evaluation
python -m unittest discover -s tests -p test_runner.py
```

## Practice with the local model

Live operation needs the existing Windows x86-64 CUDA 12 build, a
compatible NVIDIA GPU and the GGUF file listed in the
[condition](../evaluation/condition.json). Supply the directory containing
`llama-server.exe` and its libraries. If the CUDA libraries are already on
`PATH`, omit `--vendor`. Otherwise it adds their directory to the server
process's search path. The runner downloads nothing.

```sh
python -m evaluation.runner practice --model "MODEL_FILE" --engine "ENGINE_DIRECTORY" --vendor "CUDA_DIRECTORY"
```

Both readers get the [lift visit](../evaluation/practice.py). The report
says technician 7 is free at 10:08. A correct agent response cites line 2
and previews that exact delay. Inspect the printed summary and
`runs/practice-<id>/record.json`. Practice records are separate from the
comparison and say whether the checkout had pending changes.

The runner verifies the model and engine hashes, then starts a dedicated
server on 127.0.0.1 with a temporary key. It checks health, the model alias,
context size and tool template before each slot. Only the application can
execute the read-only `inspect` and `preview` functions. Each agent slot
starts a new conversation. The server stops on exit or a handled interrupt.

## Reserve the comparison once

The following command documents how the published comparison was run.
It requires a clean Git checkout and unchanged runtime files. A separate
run cannot replace any of the published outcomes.

```sh
python -m evaluation.runner measure --model "MODEL_FILE" --engine "ENGINE_DIRECTORY" --vendor "CUDA_DIRECTORY"
```

Before the first attempt, the runner creates
`runs/pump-reports-v1/record.json` with the Git revision, input fingerprint
and all 24 slots. The directory is exclusive to this run in this checkout.
There is no resume, retry or overwrite. Preserve the directory even if the
run stops. A fresh checkout has no knowledge of previous runs.

## Read a record

- Each slot starts as `unstarted`. The runner flushes an `interrupted`
  entry before execution and atomically replaces the snapshot after each
  attempt. A write failure stops the run. Use the last intact
  `record.json`. A leftover `pending.json` may be incomplete.
- A slot's `status` describes execution. Its `outcome` gives the primary
  result and `flags` includes overlapping errors. All twelve slots per
  reader count, including failures, interruptions and unstarted slots.
  The summary also counts otherwise correct decisions missing the required
  agent preview under `interpretation_correct`.
- Each `requests` entry represents one local generation attempt. Each
  `tools` entry identifies its source, so an application preview earns no
  agent credit. Unknown counts and timings are null. The record excludes
  credentials, raw replies and private reasoning.
- The high-resolution monotonic timer covers interpretation, validation
  and the application preview. Latency statistics include timed failures
  and give the number of samples. Startup, health checks and grading stay
  outside slot timing.

A nonzero exit indicates a setup problem or a stopped run. A completed
run can contain wrong answers and failed slots. Review the paired records
before drawing conclusions. Practice results cannot establish reader quality.
