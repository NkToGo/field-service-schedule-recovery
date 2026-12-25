"""Practice offline or reserve one execution of the frozen disruption protocol."""

import argparse
import json
import platform
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .disruption_grading import grade, summary
from .disruptions import FOLDER, MATERIAL, METHODS, ROOT, check, fingerprint, slots
from .protocol import decode
from .runner import save

PRACTICE = "evaluation/disruption-practice.json"
RUNNER = ("evaluation/disruption_runner.py", "evaluation/disruption_worker.py",
          "evaluation/disruption_grading.py", "evaluation/runner.py")
FROZEN = "b71606acaf92a5daaa01d0459c577785296abafb0c20336c0e7c10d750d8e5c9"


def _read(name):
    return decode((ROOT / name).read_text(encoding="utf-8"))


def prepare(mode):
    """Practice uses just the practice examples and the common execution limits."""
    if mode == "practice":
        data = _read(PRACTICE)
        condition = _read(f"{FOLDER}/condition.json")
        condition.update(id="disruptions-practice",
                         schedules=[e["id"] for e in data["schedules"]["incidents"]],
                         reports=[r["id"] for r in data["reports"]["reports"]])
    elif mode == "measure":
        condition = check(check_methods=True)
        if fingerprint(ROOT, MATERIAL) != FROZEN:
            raise ValueError("Unexpected protocol revision")
        data = {k: _read(f"{FOLDER}/{k}.json") for k in ("schedules", "reports", "answers")}
    else:
        raise ValueError("Unknown mode")
    return condition, data


def _origin(mode):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=5,
                                       stderr=subprocess.DEVNULL).strip()

    files = (PRACTICE, f"{FOLDER}/condition.json") if mode == "practice" else MATERIAL
    return {
        "revision": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--untracked-files=all")),
        "material_sha256": fingerprint(ROOT, files),
        "method_sha256": fingerprint(ROOT, METHODS),
        "runner_sha256": fingerprint(ROOT, RUNNER),
    }


def _inputs(data, name, method):
    if method == "rules":
        reports = data["reports"]
        lines = next(r["lines"] for r in reports["reports"] if r["id"] == name)
        return {"visit": reports["visit"], "lines": lines}
    schedules = data["schedules"]
    event = next(e for e in schedules["incidents"] if e["id"] == name)
    change = "absent" if "absent" in event else "overrun"
    return {"day": schedules["days"][event["day"]], change: event[change],
            "consider_overtime": event["consider_overtime"]}


def _observe(method, inputs, deadline):
    payload = json.dumps({"method": method, "inputs": inputs})
    remaining = deadline - time.perf_counter()
    if remaining <= 0:
        raise TimeoutError
    child = subprocess.run([sys.executable, "-m", "evaluation.disruption_worker"], cwd=ROOT,
                           input=payload, text=True, capture_output=True, timeout=remaining, check=True)
    return decode(child.stdout)


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _mark(slot, status):
    slot.update(status=status, grade={"score": 0, "flags": [status]})


def _attempt(slot, data, deadline):
    name, method = slot["case"], slot["method"]
    try:
        inputs = _inputs(data, name, method)
        slot["observed"] = _observe(method, inputs, deadline)
        group = "reports" if method == "rules" else "schedules"
        slot["grade"] = grade(method, inputs, data["answers"][group][name], slot["observed"])
        slot["status"] = "completed"
    except (TimeoutError, subprocess.TimeoutExpired):
        _mark(slot, "timeout")
    except ValueError:
        _mark(slot, "invalid")
    except Exception as exc:
        _mark(slot, "failed")
        slot["error"] = type(exc).__name__


def run(folder, mode):
    if mode == "measure" and folder != ROOT / "runs" / "disruptions-v1":
        raise ValueError("Measurement has one fixed reservation directory")
    if folder.exists():
        raise FileExistsError(folder)
    origin = _origin(mode)
    if mode == "measure" and origin["dirty"]:
        raise ValueError("Measurement requires a clean checkout")
    condition, data = prepare(mode)
    if origin != _origin(mode):
        raise ValueError("Source changed during preparation")
    limits = condition["limits"]
    record = {
        "mode": mode, "condition": condition["id"], "target_revision": condition["method_revision"],
        **origin, "limits": limits, "runtime": {"python": platform.python_version(),
                                              "system": platform.system(), "machine": platform.machine()},
        "reserved_utc": _utc(), "stop": "interrupted", "slots": [],
    }
    for name, method in slots(condition):
        entry = {"case": name, "method": method, "started_utc": None, "elapsed_ms": None, "observed": None}
        _mark(entry, "unstarted")
        record["slots"].append(entry)

    folder.mkdir(parents=True, exist_ok=False)
    save(folder, record)
    overall = None
    for slot in record["slots"]:
        if overall is not None and time.perf_counter() >= overall:
            record["stop"] = "overall_timeout"
            break

        # A hard stop after this snapshot consumes the attempt, even before a reply.
        start = time.perf_counter()
        if overall is None:
            overall = start + limits["seconds_total"]
        deadline = min(overall, start + limits["seconds_per_slot"])
        _mark(slot, "interrupted")
        slot["started_utc"] = _utc()
        save(folder, record)
        try:
            _attempt(slot, data, deadline)
        except KeyboardInterrupt:
            _mark(slot, "interrupted")
        end = time.perf_counter()
        slot["elapsed_ms"] = round((end - start) * 1000, 3)
        if slot["status"] == "interrupted":
            break
        if end >= deadline:
            _mark(slot, "timeout")
        if end >= overall:
            record["stop"] = "overall_timeout"
            break
        save(folder, record)
        # Check the completed attempt before allowing another worker to start.
        try:
            if _origin(mode) != origin:
                record["stop"] = "source_drift"
                _mark(slot, "source_drift")
                break
        except (OSError, subprocess.SubprocessError):
            record["stop"] = "source_check_failed"
            _mark(slot, "source_check_failed")
            break
    else:
        record["stop"] = None
    save(folder, record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("practice", "inspect", "measure"))
    parser.add_argument("record", type=Path, nargs="?", help="existing record for inspect only")
    args = parser.parse_args()
    if args.mode == "inspect":
        if args.record is None:
            parser.error("Supply the saved record path")
        try:
            record = decode(args.record.read_text(encoding="utf-8"))
            if record["condition"] not in ("disruptions-practice", "disruptions-v1"):
                raise ValueError("Unknown record")
            print(json.dumps(summary(record), indent=2))
        except (OSError, KeyError, TypeError, ValueError):
            parser.exit(1, "Cannot read this disruption record.\n")
        return
    if args.record is not None:
        parser.error("Only inspect accepts a record path")
    name = "disruptions-practice-" + uuid.uuid4().hex if args.mode == "practice" else "disruptions-v1"
    print(f"Record: runs/{name}/record.json", flush=True)
    try:
        record = run(ROOT / "runs" / name, args.mode)
    except FileExistsError:
        parser.exit(1, "Run already reserved. Preserve the existing record.\n")
    except (OSError, ValueError, subprocess.SubprocessError):
        parser.exit(1, "Stopped. Check the checkout, source fingerprints and record directory.\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Preserve the last snapshot.\n")
    print(json.dumps(summary(record), indent=2))
    if record["stop"]:
        parser.exit(1)


if __name__ == "__main__":
    main()
