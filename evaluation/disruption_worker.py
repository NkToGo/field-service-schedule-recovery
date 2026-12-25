"""Run one isolated method on a single, unlabelled JSON input."""

import json
import sys
from itertools import combinations

from planner import clock
from planner.day import parse_day
from planner.day.check import check
from planner.day.recovery import recover

from . import rules
from .protocol import Briefing, decode


def _conflicts(issues):
    return [[i.technician, i.visit, i.code] for i in issues]


def retain(day, **event):
    """Try every subset, dropping the fewest visits, then the earliest IDs."""
    flexible = sorted(v.id for v in day.visits if not v.locked)
    best = None
    for count in range(len(flexible) + 1):
        for gaps in combinations(flexible, count):
            stops = [[v.technician, v.id, clock(v.start)] for v in day.visits if v.id not in gaps]
            proposal = {
                "assignments": [{"visit": v, "technician": n, "start": t} for n, v, t in stops],
                "uncovered": list(gaps),
            }
            review = check(day, proposal, **event)
            if not review.issues and best is None:
                best = {"stops": stops, "uncovered": list(gaps)}
    if best is None:
        # The last subset drops all flexible work and exposes only fixed conflicts.
        return {"regular": [], "conflicts": _conflicts(review.issues), "requests": []}
    return {"regular": [best], "conflicts": [], "requests": []}


def _option(option):
    proposal = option.proposal()
    row = {
        "stops": [[a["technician"], a["visit"], a["start"]] for a in proposal["assignments"]],
        "uncovered": sorted(proposal["uncovered"]),
    }
    if option.overtime_needed:
        row["minutes"] = {str(n): minutes for n, minutes in option.overtime_needed.items()}
    # Preserve unexpected authorizations so that the independent grader rejects them.
    limits = {str(r.technician): r.limit for r in option.review.returns if r.limit}
    if limits:
        row["authorized"] = limits
    return row


def observe(method, inputs):
    if method == "rules":
        briefing = Briefing(inputs["visit"])
        return rules.interpret(briefing.inputs(inputs["lines"]))
    day = parse_day(inputs["day"])
    event = {"absent": inputs["absent"]} if "absent" in inputs else {"overrun": tuple(inputs["overrun"])}
    if method == "retain":
        return retain(day, **event)
    if method != "recover":
        raise ValueError("Unknown scheduling method")
    caps = {int(k): v for k, v in inputs["consider_overtime"].items()}
    result = recover(day, **event, consider_overtime=caps)
    return {
        "regular": [_option(o) for o in result.options],
        "conflicts": _conflicts(result.conflicts),
        "requests": [_option(o) for o in result.requests],
    }


if __name__ == "__main__":
    job = decode(sys.stdin.read())
    print(json.dumps(observe(job["method"], job["inputs"]), allow_nan=False))
