"""Shared inputs, read-only tools and grading for one report at a time."""

import json
import re
from copy import deepcopy

from planner import clock, plan


def decode(text):
    """Read one JSON value without accepting duplicate fields or nonfinite literals."""
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return obj

    def invalid(value):
        raise ValueError("Invalid JSON number")

    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid)


def _options(result):
    return [
        {"technician": o.technician, "depart": clock(o.depart),
         "latest": clock(o.latest_departure), "back": clock(o.back)}
        for o in result.options
    ]


class Briefing:
    """Validate the entire visit before exposing any report to either method."""

    def __init__(self, data):
        self._data = deepcopy(data)
        self._result = plan(self._data)
        self._roster = {t["id"]: t for t in self._data["technicians"]}

    def inputs(self, lines):
        if not isinstance(lines, list) or not lines or any(
            not isinstance(line, str) or not line.strip() for line in lines
        ):
            raise ValueError("A report needs nonempty lines")
        return {
            "now": self._data["earliest_departure"],
            "visit": deepcopy(self._data),
            "options": _options(self._result),
            "report": [{"line": n, "text": line} for n, line in enumerate(lines, 1)],
        }

    def _technician(self, number):
        if type(number) is not int or number not in self._roster:
            raise ValueError("Unknown technician")
        return self._roster[number]

    def _check_change(self, action, number, until):
        self._technician(number)
        if action == "absent" and until is None:
            return
        if (action == "delay" and isinstance(until, str)
                and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", until)
                and until >= self._data["earliest_departure"]):
            return
        raise ValueError("Expected absence or a same-day delay from the current time")

    def tool(self, name, args):
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be an object")
        if name == "inspect" and set(args) == {"technician"}:
            number = args["technician"]
            return {
                "technician": deepcopy(self._technician(number)),
                "options": [o for o in _options(self._result) if o["technician"] == number],
                "conflicts": list(self._result.excluded.get(number, ())),
            }
        if name != "preview" or set(args) != {"action", "technician", "until"}:
            raise ValueError("Unknown tool or invalid arguments")
        action, number, until = args["action"], args["technician"], args["until"]
        self._check_change(action, number, until)
        data = deepcopy(self._data)
        tech = next(t for t in data["technicians"] if t["id"] == number)
        # A delay can only shorten existing free time. It cannot open a busy gap.
        tech["availability"] = [] if action == "absent" else [
            [max(start, until), end] for start, end in tech["availability"] if end > until
        ]
        result = plan(data)
        return {"options": _options(result), "conflicts": list(result.excluded.get(number, ()))}

    def validate(self, decision, line_count):
        fields = {"action", "technician", "until", "reason", "evidence"}
        if not isinstance(decision, dict) or set(decision) != fields:
            raise ValueError("Expected exactly five decision fields")
        refs = decision["evidence"]
        if (not isinstance(refs, list) or not refs
                or any(type(n) is not int or not 1 <= n <= line_count for n in refs)
                or len(set(refs)) != len(refs)):
            raise ValueError("Evidence must cite distinct lines of this report")
        reason = decision["reason"]
        if decision["action"] == "refer":
            if (decision["technician"] is not None or decision["until"] is not None
                    or reason not in ("unknown_id", "missing_id", "conflict", "uncertain", "unclear")):
                raise ValueError("A referral requires a reason and no change")
        else:
            if reason is not None:
                raise ValueError("Only referrals have a reason")
            self._check_change(decision["action"], decision["technician"], decision["until"])

    def grade(self, expected, prediction, line_count, *, method, previews=()):
        """Grade a completed response. For the agent pass all successful preview arguments."""
        if method not in ("rules", "agent"):
            raise ValueError("Unknown comparison method")
        self.validate(expected, line_count)
        try:
            self.validate(prediction, line_count)
        except ValueError:
            return "invalid"
        if prediction["action"] == "refer":
            if expected["action"] != "refer":
                return "unnecessary_referral"
            if prediction["reason"] != expected["reason"]:
                return "wrong_reason"
        elif expected["action"] == "refer":
            return "missed_referral"
        elif any(prediction[k] != expected[k] for k in ("action", "technician", "until")):
            return "wrong_change"
        if set(prediction["evidence"]) != set(expected["evidence"]):
            return "wrong_evidence"
        if method == "agent" and prediction["action"] != "refer":
            change = {k: prediction[k] for k in ("action", "technician", "until")}
            if change not in previews:
                return "missing_preview"
        return "correct"
