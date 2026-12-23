"""Practice on an independent visit or run the frozen local comparison once."""

import argparse
import json
import os
import statistics
import subprocess
import time
import uuid
from collections import Counter
from pathlib import Path

from . import practice
from .__main__ import ROOT, check, fingerprint, slots
from .local import Failure, launch
from .protocol import Briefing, decode
from .reader import attempt, score


def provenance():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=5,
                                       stderr=subprocess.DEVNULL).strip()

    return {"revision": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--untracked-files=all")),
            "fingerprint": fingerprint(ROOT)}


def save(folder, record):
    """Keep the previous snapshot intact until the replacement has been flushed."""
    tmp = folder / "pending.json"
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, folder / "record.json")


def _failure(slot, code):
    flags = [code]
    if code in ("malformed_tool", "unknown_tool", "invalid_arguments", "tool_error", "tool_limit"):
        flags.append("tool_failure")
    slot.update(status="interrupted" if code == "interrupted" else "failed",
                outcome=code, flags=flags, score=0)


def _run_slot(slot, briefing, inputs, condition, server, deadline, answer):
    stop = None
    try:
        attempt(slot, briefing, inputs, condition, server, deadline)
    except Failure as exc:
        _failure(slot, exc.code)
        if exc.stop:
            stop = exc.code
    else:
        slot["status"] = "completed"
    # Even a failed application preview can leave a valid decision to audit.
    if slot["decision"] is not None:
        score(slot, briefing, answer, len(inputs["report"]))
    return stop


def run(folder, condition, server, origin, visit, reports, answers, *, mode):
    if mode == "measure" and (list(reports) != condition["reports"] or origin["dirty"]):
        raise Failure("data_drift")
    order = slots(dict(condition, reports=list(reports)))
    record = {
        "mode": mode, "condition": condition["id"], **origin, "stop": "interrupted",
        "slots": [
            {"report": name, "method": method, "status": "unstarted", "score": 0,
             "outcome": "unstarted", "flags": [], "decision": None, "elapsed_ms": None,
             "requests": [], "tools": []}
            for name, method in order
        ],
    }
    folder.mkdir(parents=True, exist_ok=False)
    save(folder, record)
    deadline = None
    for index, slot in enumerate(record["slots"], 1):
        try:
            if deadline is not None and time.perf_counter() >= deadline:
                raise Failure("campaign_timeout")
            if provenance() != origin:
                raise Failure("data_drift")
            name = slot["report"]
            briefing = Briefing(visit)
            inputs = briefing.inputs(reports[name])
            health_limit = time.perf_counter() + 10
            server.verify(min(health_limit, deadline) if deadline is not None else health_limit)
            if deadline is not None and time.perf_counter() >= deadline:
                raise Failure("campaign_timeout")
        except Failure as exc:
            expired = deadline is not None and time.perf_counter() >= deadline
            record["stop"] = "campaign_timeout" if expired else exc.code
            break
        except (ValueError, OSError, subprocess.SubprocessError):
            record["stop"] = "preflight_error"
            break

        # If execution is killed, the last snapshot still consumes this slot.
        _failure(slot, "interrupted")
        slot.update(requests=None, tools=None)
        save(folder, record)
        slot.update(requests=[], tools=[])
        if deadline is None:
            deadline = time.perf_counter() + condition["limits"]["campaign_seconds"]
        try:
            stop = _run_slot(slot, briefing, inputs, condition, server, deadline, answers[name])
        except KeyboardInterrupt:
            stop = "interrupted"
            _failure(slot, stop)
        except Exception:
            stop = "runner_error"
            _failure(slot, stop)
        if time.perf_counter() >= deadline:
            stop = "campaign_timeout"
        if stop or index == len(record["slots"]):
            record["stop"] = stop
            break
        save(folder, record)
    save(folder, record)
    return record


def summary(record):
    result = {"mode": record["mode"], "stop": record["stop"]}
    for method in ("rules", "agent"):
        rows = [s for s in record["slots"] if s["method"] == method]
        times = [s["elapsed_ms"] for s in rows if s["elapsed_ms"] is not None]
        correct = sum(s["score"] for s in rows)
        result[method] = {
            "slots": len(rows), "correct": correct,
            "correct_referrals": sum(s["score"] and s["decision"]["action"] == "refer" for s in rows),
            "interpretation_correct": correct + sum(s["outcome"] == "missing_preview" for s in rows),
            "statuses": dict(Counter(s["status"] for s in rows)),
            "errors": dict(Counter(flag for s in rows for flag in s["flags"])),
            "latency_ms": {"n": len(times), "median": statistics.median(times) if times else None,
                           "max": max(times, default=None)},
        }
    return result


def _read(path):
    return decode(path.read_text(encoding="utf-8"))


def execute(args):
    origin = provenance()
    condition = check()
    if args.mode == "practice":
        name = "practice-" + uuid.uuid4().hex
        visit = practice.visit()
        reports = {"lift": practice.LINES}
        answers = {"lift": practice.ANSWER}
    else:
        if origin["dirty"]:
            raise Failure("dirty_checkout")
        name = condition["id"]
        visit = _read(ROOT / condition["simulation"])
        reports = {r["id"]: r["lines"] for r in _read(ROOT / "evaluation/reports.json")}
        answers = _read(ROOT / "evaluation/answers.json")
    folder = ROOT / "runs" / name
    if folder.exists():
        raise Failure("already_reserved")
    with launch(condition, args.model, args.engine, args.vendor) as server:
        print(f"Record: runs/{name}/record.json", flush=True)
        return run(folder, condition, server, origin, visit, reports, answers, mode=args.mode)


def main():
    parser = argparse.ArgumentParser(prog="python -m evaluation.runner", description=__doc__)
    parser.add_argument("mode", choices=("practice", "measure"))
    parser.add_argument("--model", type=Path, required=True, help="local GGUF file")
    parser.add_argument("--engine", type=Path, required=True, help="directory with llama-server.exe")
    parser.add_argument("--vendor", type=Path, help="CUDA library directory for the child process")
    args = parser.parse_args()
    try:
        record = execute(args)
    except Failure as exc:
        parser.exit(1, f"Stopped ({exc.code}).\n")
    except (OSError, ValueError, subprocess.SubprocessError):
        parser.exit(1, "Stopped. Check the frozen files, Git checkout, runtime and record directory.\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Preserve any reserved slots.\n")
    print(json.dumps(summary(record), indent=2))
    if record["stop"]:
        parser.exit(1)


if __name__ == "__main__":
    main()
