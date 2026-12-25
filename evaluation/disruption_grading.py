"""Check recorded observations without rerunning the scheduling or reading methods."""

from collections import Counter

from planner import clock
from planner.day import parse_day
from planner.day.check import check

from .protocol import Briefing


def _report(inputs, answer, observed):
    briefing = Briefing(inputs["visit"])
    outcome = briefing.grade(answer, observed, len(inputs["lines"]), method="rules")
    flags = [] if outcome == "correct" else [outcome]
    if outcome not in ("invalid", "wrong_evidence") and set(observed["evidence"]) != set(answer["evidence"]):
        flags.append("wrong_evidence")
    return {"score": int(not flags), "flags": flags,
            "review": outcome == "invalid" or observed["action"] == "refer"}


def _valid(day, event, caps, row, request, retain):
    """Check the actual stops first with no authorization, then with the exact request."""
    fields = {"stops", "uncovered", "minutes"} if request else {"stops", "uncovered"}
    if not isinstance(row, dict) or set(row) != fields or not isinstance(row["stops"], list):
        return False
    try:
        proposal = {
            "assignments": [{"visit": v, "technician": n, "start": t} for n, v, t in row["stops"]],
            "uncovered": row["uncovered"],
        }
        review = check(day, proposal, **event)
        if retain and (request or review.changes):
            return False
        if not request:
            return not review.issues
        needed = {str(r.technician): r.overtime for r in review.returns if r.overtime}
        if (not needed or row["minutes"] != needed or any(type(m) is not int for m in row["minutes"].values())
                or any(m > caps.get(n, 0) for n, m in needed.items())
                or any(i.code != "overtime" for i in review.issues)):
            return False
        return not check(day, proposal, overtime={int(n): m for n, m in needed.items()}, **event).issues
    except (TypeError, ValueError):
        return False


def _conflict_counts(rows):
    counts = Counter()
    for item in rows:
        number, visit, code = item
        if type(number) is not int or (visit is not None and not isinstance(visit, str)) or not isinstance(code, str):
            raise ValueError("Invalid conflict")
        counts[number, visit, code] += 1
    return counts


def _schedule(method, inputs, answer, observed):
    fields = {"regular", "requests", "conflicts"}
    if set(observed) != fields or any(not isinstance(observed[k], list) for k in fields):
        raise ValueError("Invalid schedule response")
    day = parse_day(inputs["day"])
    event = {"absent": inputs["absent"]} if "absent" in inputs else {"overrun": tuple(inputs["overrun"])}
    expected = answer["regular"]
    requests = answer["requests"]
    if method == "retain":
        gaps = answer["retain_gaps"]
        expected = [] if gaps is None else [{
            "stops": [[v.technician, v.id, clock(v.start)] for v in day.visits if v.id not in gaps],
            "uncovered": gaps,
        }]
        requests = []

    flags = []
    result = {"flags": flags, "state": "blocked", "kept": None, "avoidable_gaps": None}
    for group, key in (("regular", expected), ("requests", requests)):
        rows = observed[group]
        if rows != key:
            flags.append("wrong_" + group)
        for index, row in enumerate(rows):
            valid = _valid(day, event, inputs["consider_overtime"], row,
                           request=group == "requests", retain=method == "retain")
            if not valid:
                flags.append(f"invalid_{group}_{index + 1}")
            if group == "regular" and index == 0:
                if valid:
                    result["state"] = "partial" if row["uncovered"] else "complete"
                    result["kept"] = [stop[1] for stop in row["stops"]]
                    if answer["regular"]:
                        result["avoidable_gaps"] = len(answer["regular"][0]["stops"]) - len(row["stops"])
                else:
                    result["state"] = "invalid"

    fixed, reported = _conflict_counts(answer["conflicts"]), _conflict_counts(observed["conflicts"])
    for kind, delta in (("missed_conflicts", fixed - reported), ("extra_conflicts", reported - fixed)):
        if delta:
            flags.append(kind)
            result[kind] = [list(item) for item in delta.elements()]
    result["score"] = int(not flags)
    return result


def grade(method, inputs, answer, observed):
    if method == "rules":
        return _report(inputs, answer, observed)
    if method not in ("retain", "recover"):
        raise ValueError("Unknown scheduling method")
    try:
        return _schedule(method, inputs, answer, observed)
    except (KeyError, TypeError, ValueError):
        return {"score": 0, "flags": ["invalid"], "state": "invalid", "kept": None}


def summary(record):
    """Include every reserved slot. Only paired regular plans contribute visits."""
    result = {"mode": record["mode"], "stop": record["stop"]}
    schedules = {}
    for method in ("retain", "recover", "rules"):
        rows = [s for s in record["slots"] if s["method"] == method]
        totals = result[method] = {
            "correct": sum(s["grade"]["score"] for s in rows), "slots": len(rows),
            "statuses": dict(Counter(s["status"] for s in rows)),
            "flags": dict(Counter(f for s in rows for f in s["grade"]["flags"])),
        }
        if method == "rules":
            totals["manual_review"] = sum(s["grade"].get("review", True) for s in rows)
            totals["correct_referrals"] = sum(s["grade"]["score"] and s["grade"]["review"] for s in rows)
            automatic = [s for s in rows if not s["grade"].get("review", True)]
            totals["automatic_correct"] = sum(s["grade"]["score"] for s in automatic)
            totals["automatic_proposals"] = len(automatic)
            totals["fewer_reviews_without_errors"] = (record["stop"] is None and bool(automatic)
                                                     and totals["automatic_correct"] == len(automatic))
        else:
            totals["states"] = dict(Counter(s["grade"].get("state", "unresolved") for s in rows))
            for s in rows:
                schedules.setdefault(s["case"], {})[method] = s["grade"].get("kept")

    pairs = {name: {m: len(ids) for m, ids in plans.items()} for name, plans in schedules.items()
             if len(plans) == 2 and None not in plans.values()}
    result["coverage"] = {
        "paired": pairs, "excluded": [name for name in schedules if name not in pairs],
        "retained": sum(p["retain"] for p in pairs.values()),
        "recovered": sum(p["recover"] for p in pairs.values()),
        "improved": (record["stop"] is None
                     and all(result[m]["correct"] == result[m]["slots"] for m in ("retain", "recover"))
                     and all(p["recover"] >= p["retain"] for p in pairs.values())
                     and any(p["recover"] > p["retain"] for p in pairs.values())),
    }
    return result
