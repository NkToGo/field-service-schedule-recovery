"""Verify the frozen disruption exercises without importing any method under test."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from scripts.recovery_reference import exhaustive

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "evaluation/disruptions-v1"
MATERIAL = (
    "docs/disruption-protocol.md", "evaluation/disruptions.py", "scripts/recovery_reference.py",
    f"{FOLDER}/condition.json", f"{FOLDER}/schedules.json", f"{FOLDER}/reports.json",
    f"{FOLDER}/answers.json",
)
METHODS = (
    "planner/__init__.py", "planner/inputs.py", "planner/day/__init__.py",
    "planner/day/recovery.py", "planner/day/check.py", "evaluation/__init__.py",
    "evaluation/protocol.py", "evaluation/rules.py",
)


def fingerprint(root, names):
    digest = hashlib.sha256()
    for name in names:
        data = (root / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return digest.hexdigest()


def slots(condition):
    """Alternate the two scheduling methods, then read each report once."""
    for index, name in enumerate(condition["schedules"]):
        methods = condition["schedule_methods"]
        for method in (methods if index % 2 == 0 else methods[::-1]):
            yield name, method
    for name in condition["reports"]:
        for method in condition["report_methods"]:
            yield name, method


def _unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return row


def _minute(text):
    if not isinstance(text, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", text):
        raise ValueError("Expected a time on the same day")
    return int(text[:2]) * 60 + int(text[3:])


def _schedule(plan):
    result = {
        "stops": [[tech, name, f"{start // 60:02}:{start % 60:02}"] for tech, name, start in plan.stops],
        "uncovered": list(plan.uncovered),
    }
    if plan.overtime:
        result["minutes"] = {str(tech): minutes for tech, minutes in plan.overtime}
    return result


def _check_schedule(day, event, answer):
    name = event["id"]
    crew = {t["id"] for t in day["technicians"]}
    locked = {v["id"]: v["technician"] for v in day["visits"] if v["locked"]}
    active = {v["id"]: v for v in day["visits"] if v["start"] < day["now"]}
    absent, overrun = event.get("absent"), event.get("overrun")
    caps = {int(k): v for k, v in event["consider_overtime"].items()}
    if (absent is None) == (overrun is None):
        raise ValueError(f"{name} needs exactly one disruption")
    if not caps.keys() <= crew - {absent} or any(type(n) is not int or n < 0 for n in caps.values()):
        raise ValueError(f"{name} has invalid overtime limits")
    if absent is not None:
        if absent not in crew or any(v["technician"] == absent for v in active.values()):
            raise ValueError(f"{name} needs a known technician without active work")
    else:
        visit, until = overrun
        stop = active.get(visit)
        if not stop or _minute(until) <= _minute(stop["start"]) + stop["duration_minutes"]:
            raise ValueError(f"{name} must extend an active visit")

    regular, requests, _ = exhaustive(day, absent=absent, overrun=overrun, consider_overtime=caps)
    if (answer["regular"] != list(map(_schedule, regular))
            or answer["requests"] != list(map(_schedule, requests))):
        raise ValueError(f"{name} differs from independent enumeration")

    # Reasons and unchanged-booking gaps are hand-labelled, outside the search.
    gaps = answer["retain_gaps"]
    blocked = not regular
    if bool(answer["conflicts"]) != blocked or (gaps is None) != blocked:
        raise ValueError(f"{name} needs conflicts only when regular shifts are blocked")
    flexible = {v["id"] for v in day["visits"] if not v["locked"]}
    if gaps is not None and (gaps != sorted(set(gaps)) or not set(gaps) <= flexible):
        raise ValueError(f"{name} has invalid baseline gaps")
    for tech, visit, code in answer["conflicts"]:
        if code == "overtime":
            valid = visit is None and tech in crew - {absent}
        else:
            valid = code in ("absent", "travel", "overlap", "window") and locked.get(visit) == tech
        if not valid:
            raise ValueError(f"{name} conflict does not identify a fixed stop or return")


def _check_report(visit, report, answer):
    if set(report) != {"id", "lines"} or set(answer) != {"action", "technician", "until", "reason", "evidence"}:
        raise ValueError(f"{report['id']} needs a separate report and five-field answer")
    lines, refs = report["lines"], answer["evidence"]
    if (not lines or any(not line.strip() for line in lines) or not refs or len(set(refs)) != len(refs)
            or any(type(n) is not int or not 1 <= n <= len(lines) for n in refs)):
        raise ValueError(f"{report['id']} needs distinct evidence lines from its own report")
    action, tech, until, reason = (answer[k] for k in ("action", "technician", "until", "reason"))
    if action == "refer":
        valid = tech is None and until is None and reason in (
            "missing_id", "unknown_id", "uncertain", "conflict", "unclear")
    else:
        valid = reason is None and type(tech) is int and tech in {t["id"] for t in visit["technicians"]} and (
            (action == "absent" and until is None)
            or (action == "delay" and _minute(until) >= _minute(visit["earliest_departure"])))
    if not valid:
        raise ValueError(f"{report['id']} has an invalid reference decision")


def check(root=ROOT, *, check_methods=False):
    folder = root / FOLDER
    if fingerprint(root, MATERIAL) != (folder / "inputs.sha256").read_text(encoding="ascii").strip():
        raise ValueError("Material differs from the frozen disruption protocol")

    def load(name):
        return json.loads((folder / name).read_text(encoding="utf-8"), object_pairs_hook=_unique)

    condition = load("condition.json")
    if check_methods and fingerprint(root, METHODS) != condition["method_sha256"]:
        raise ValueError("Method sources differ from the declared revision")
    schedules, reports, answers = load("schedules.json"), load("reports.json"), load("answers.json")
    for group, rows in [("schedules", schedules["incidents"]), ("reports", reports["reports"])]:
        ids = [row["id"] for row in rows]
        if ids != condition[group] or len(set(ids)) != len(ids) or set(ids) != answers[group].keys():
            raise ValueError(f"Order, IDs or answer key differ for {group}")

    for name, day in schedules["days"].items():
        original, _, _ = exhaustive(day)
        if not original or original[0].changed or original[0].uncovered:
            raise ValueError(f"{name} does not start with a feasible original schedule")
    for event in schedules["incidents"]:
        _check_schedule(schedules["days"][event["day"]], event, answers["schedules"][event["id"]])
    for report in reports["reports"]:
        _check_report(reports["visit"], report, answers["reports"][report["id"]])
    return condition


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-methods", action="store_true", help="also check the target source files")
    args = parser.parse_args()
    try:
        condition = check(check_methods=args.check_methods)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{condition['id']} | {len(condition['schedules'])} incidents | "
          f"{len(condition['reports'])} reports | {len(list(slots(condition)))} planned attempts")
    print("Method sources verified." if args.check_methods else "Method sources not checked.")
    print("No trials run. No scores recorded.")


if __name__ == "__main__":
    main()
