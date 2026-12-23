import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from planner.day import parse_day
from planner.day.check import Assignment, Change, DepotReturn, check

ROOT = Path(__file__).resolve().parents[1]
DAY = ROOT / "cases/team-day.json"
MOVE = ROOT / "cases/move-market.json"
PARTIAL = ROOT / "cases/market-uncovered.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def assignment(proposal, name):
    return next(row for row in proposal["assignments"] if row["visit"] == name)


def uncover(proposal, name):
    proposal["assignments"].remove(assignment(proposal, name))
    proposal["uncovered"].append(name)


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.day = parse_day(read(DAY))
        self.plan = read(MOVE)

    def test_move_is_checked_independently_and_without_edits(self):
        self.plan["assignments"].reverse()
        original = deepcopy(self.plan)
        with patch("planner.day.forecast", side_effect=AssertionError("unexpected forecast")):
            result = check(self.day, self.plan, overrun=("V101", "13:00"))
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.changes, (Change("V103", Assignment(14, 840), Assignment(38, 855)),))
        self.assertEqual(result.returns, (DepotReturn(14, 837, 0, 0), DepotReturn(27, 901, 0, 0),
                                          DepotReturn(38, 915, 0, 0)))
        self.assertEqual(self.plan, original)
        self.assertEqual(self.day, parse_day(read(DAY)))
        self.assertEqual(check(self.day, read(MOVE), overrun=("V101", "13:00")), result)

    def test_unreachable_lock_then_overlap_and_active_window_breach(self):
        late = check(self.day, self.plan, overrun=("V101", "13:01"))
        self.assertEqual(late.status, "infeasible")
        issue, = late.issues
        self.assertEqual((issue.code, issue.visit, issue.locked), ("travel", "V102", True))
        self.assertIn("earliest arrival 13:16", issue.detail)
        overlap = check(self.day, self.plan, overrun=("V101", "13:21"))
        self.assertEqual([(i.visit, i.code) for i in overlap.issues],
                         [("V101", "window"), ("V102", "overlap")])

    def test_absence_and_explicit_gaps(self):
        partial = check(self.day, read(PARTIAL), absent=38)
        self.assertEqual(partial.status, "partial")
        self.assertEqual(partial.uncovered, ("V301",))
        self.assertEqual([r.technician for r in partial.returns], [14, 27])
        blocked = check(self.day, self.plan, absent=27)
        self.assertEqual([(i.visit, i.code, i.locked) for i in blocked.issues],
                         [("V201", "absent", False), ("V202", "absent", True)])
        uncover(self.plan, "V202")
        uncover(self.plan, "V201")
        impossible = check(self.day, self.plan, absent=27)
        self.assertEqual(impossible.status, "infeasible")
        self.assertEqual(impossible.uncovered, ("V201", "V202"))
        self.assertEqual(impossible.issues[0].code, "lock")
        self.assertIn("absent", impossible.issues[0].detail)

    def test_cannot_move_drop_or_retime_active_or_locked_visits(self):
        for name, code in [("V101", "in_progress"), ("V102", "lock")]:
            for edit in [{"technician": 38}, {"start": "13:20"}, None]:
                plan = read(MOVE)
                if edit:
                    assignment(plan, name).update(edit)
                else:
                    uncover(plan, name)
                with self.subTest(name=name, edit=edit):
                    result = check(self.day, plan, overrun=("V101", "13:10"))
                    self.assertIn(code, [issue.code for issue in result.issues])
                    if name == "V101":
                        self.assertIn("travel", [issue.code for issue in result.issues])

    def test_current_location_and_later_shift_constrain_first_drive(self):
        for name, start, problem in [
            ("V201", "12:39", "past_start"), ("V201", "12:51", "travel"),
            ("V201", "12:52", None), ("V301", "12:59", "before_shift"),
            ("V301", "13:19", "travel"), ("V301", "13:20", None),
        ]:
            with self.subTest(name=name, start=start):
                plan = read(MOVE)
                assignment(plan, name)["start"] = start
                result = check(self.day, plan)
                if problem:
                    self.assertIn(problem, [i.code for i in result.issues])
                else:
                    self.assertEqual(result.status, "complete")

    def test_from_school_to_mill_uses_twelve_minutes_not_the_reverse_ten(self):
        school = assignment(self.plan, "V201")
        school["start"] = "13:33"
        self.assertEqual(check(self.day, self.plan).status, "complete")
        school["start"] = "13:34"
        conflict, = check(self.day, self.plan).issues
        self.assertEqual((conflict.visit, conflict.code, conflict.locked), ("V202", "travel", True))
        self.assertIn("earliest arrival 14:16", conflict.detail)

    def test_skill_window_and_overlap_at_the_same_location(self):
        assignment(self.plan, "V103")["technician"] = 27
        self.assertIn("skill", [i.code for i in check(self.day, self.plan).issues])
        for start in ["13:59", "14:16"]:
            assignment(self.plan, "V103").update(technician=38, start=start)
            self.assertEqual([i.code for i in check(self.day, self.plan).issues], ["window"])
        assignment(self.plan, "V103")["start"] = "13:49"
        self.assertIn("overlap", [i.code for i in check(self.day, self.plan).issues])

    def test_directed_return_and_technician_specific_overtime_limit(self):
        data = read(DAY)
        data["technicians"][2]["shift"][1] = "15:10"
        day = parse_day(data)
        for allowance in [None, {38: 4}, {27: 5}]:
            result = check(day, self.plan, overtime=allowance)
            self.assertEqual([i.code for i in result.issues], ["overtime"])
            self.assertEqual(result.returns[-1].overtime, 5)
        allowed = check(day, self.plan, overtime={38: 5})
        self.assertEqual(allowed.status, "complete")
        self.assertEqual(allowed.returns[-1], DepotReturn(38, 915, 5, 5))
        assignment(self.plan, "V103")["start"] = "14:16"
        self.assertEqual([i.code for i in check(day, self.plan, overtime={38: 6}).issues], ["window"])

    def test_return_is_required_even_after_removing_the_last_visit(self):
        data = read(DAY)
        data["technicians"][2]["location"] = "Clinic"
        data["travel_minutes"]["Clinic"]["Depot"] = 250
        day = parse_day(data)
        result = check(day, read(PARTIAL))
        self.assertEqual(result.returns[-1], DepotReturn(38, 1030, 10, 0))
        self.assertEqual(result.status, "infeasible")

    def test_invalid_facts_and_proposal_cannot_grant_overtime(self):
        for limits in [False, {38: True}, {38: -1}, {38: 1.5}, {99: 1}, {38: 420}]:
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                check(self.day, self.plan, overtime=limits)
        for event in [{"absent": 14}, {"absent": 27, "overrun": ("V101", "13:10")},
                      {"overrun": ("V102", "13:50")}, {"overrun": ("V101", "12:55")}]:
            with self.subTest(event=event), self.assertRaises(ValueError):
                check(self.day, self.plan, **event)
        with self.assertRaisesRegex(ValueError, "unknown field"):
            check(self.day, dict(self.plan, overtime={38: 20}))

    def test_every_visit_is_accounted_for_once(self):
        rows = self.plan["assignments"]
        for proposal, reason in [
            ({"assignments": rows}, "missing uncovered"),
            (dict(self.plan, assignments=rows[:-1]), "missing visits V301"),
            (dict(self.plan, assignments=rows + [rows[0]]), "duplicate visit"),
            (dict(self.plan, uncovered=["V103"]), "duplicate visit"),
            (dict(self.plan, assignments=rows[:-1], uncovered=["V301", "V301"]), "duplicate visit"),
            (dict(self.plan, uncovered=["other"]), "unknown visit"),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                check(self.day, proposal)
        for edit in [{"visit": 3}, {"technician": True}, {"technician": 99}, {"start": "24:00"},
                     {"duration_minutes": 5}, {"locked": False}, {"location": "Depot"}]:
            proposal = read(MOVE)
            proposal["assignments"][0].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                check(self.day, proposal)


class CommandTests(unittest.TestCase):
    def command(self, *args, day=DAY):
        return subprocess.run([sys.executable, "-m", "planner.day", day, *args],
                              cwd=ROOT, capture_output=True, text=True)

    def test_complete_partial_and_infeasible(self):
        valid = self.command("--check", MOVE, "--overrun", "V101", "13:00")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertIn("COMPLETE", valid.stdout)
        self.assertIn("Tech 14 at 14:00 -> Tech 38 at 14:15", valid.stdout)
        partial = self.command("--check", PARTIAL, "--absent", "38")
        self.assertEqual(partial.returncode, 1)
        self.assertIn("PARTIAL", partial.stdout)
        self.assertIn("V301 uncovered", partial.stdout)
        bad = self.command("--check", MOVE, "--overrun", "V101", "13:01")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("INFEASIBLE", bad.stdout)
        self.assertIn("V102 [LOCKED]", bad.stdout)
        self.assertIn("earliest arrival 13:16", bad.stdout)

    def test_reject_ambiguous_inputs_before_display(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.json"
            path.write_text('{"assignments":[],"assignments":[]}', encoding="utf-8")
            for args in [("--check", path), ("--check", MOVE, "--check", PARTIAL),
                         ("--overtime-limit", "38", "1"),
                         ("--check", MOVE, "--overtime-limit", "38", "2", "--overtime-limit", "38", "3")]:
                result = self.command(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")

    def test_overtime_comes_from_a_separate_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = read(DAY)
            data["technicians"][2]["shift"][1] = "15:10"
            path = Path(tmp) / "short-shift.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            for minutes, code in [(4, 1), (5, 0)]:
                result = self.command("--check", MOVE, "--overtime-limit", "38", str(minutes), day=path)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn("15:15", result.stdout)
                self.assertIn("No overtime approved.", result.stdout)
