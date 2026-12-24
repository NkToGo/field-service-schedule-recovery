import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planner.day import parse_day
from planner.day.check import check
from planner.day.recovery import recover

ROOT = Path(__file__).resolve().parents[1]
LATE = ROOT / "cases/late-repairs.json"


def read(path=LATE):
    return json.loads(path.read_text(encoding="utf-8"))


class OvertimeTests(unittest.TestCase):
    def setUp(self):
        self.day = parse_day(read())

    def test_compare_regular_and_least_time_for_each_gain(self):
        baseline = recover(self.day, absent=7)
        caps = {42: 10, 56: 15}
        result = recover(self.day, absent=7, consider_overtime=caps)
        self.assertEqual(result.options, baseline.options)
        self.assertEqual(result.conflicts, baseline.conflicts)
        self.assertEqual(baseline.requests, ())
        regular, = result.options
        self.assertEqual(regular.review.uncovered, ("R1", "R2"))
        self.assertEqual(regular.overtime_needed, {})

        both, hall = result.requests
        self.assertEqual(both.overtime_needed, {42: 5, 56: 12})
        self.assertEqual(both.review.uncovered, ())
        self.assertEqual(hall.overtime_needed, {42: 5})
        self.assertEqual(hall.review.uncovered, ("R2",))
        # A 15:15 start at the Hall would fit the cap but waste five minutes.
        self.assertEqual([(m.visit, m.proposed.technician, m.proposed.start)
                          for m in both.review.changes], [("R1", 42, 910), ("R2", 56, 960)])
        self.assertEqual([(r.technician, r.back) for r in both.review.returns], [(42, 950), (56, 1002)])
        self.assertEqual(caps, {42: 10, 56: 15})
        self.assertEqual(self.day, parse_day(read()))

    def test_exact_caps_just_short_and_unlisted_technicians(self):
        for caps, expected in [
            ({42: 4, 56: 11}, []),
            ({42: 5, 56: 11}, [{42: 5}]),
            ({42: 4, 56: 12}, [{56: 12}]),
            ({56: 30}, [{56: 12}]),
            ({42: 5, 56: 12}, [{42: 5, 56: 12}, {42: 5}]),
            ({42: 0}, []),
        ]:
            with self.subTest(caps=caps):
                result = recover(self.day, absent=7, consider_overtime=caps)
                self.assertEqual([o.overtime_needed for o in result.requests], expected)

    def test_request_still_fails_without_separate_approval_for_each_technician(self):
        result = recover(self.day, absent=7, consider_overtime={42: 30, 56: 30})
        both = result.requests[0]
        proposal = both.proposal()
        self.assertEqual(set(proposal), {"assignments", "uncovered"})
        self.assertEqual(both.review, check(self.day, proposal, absent=7))
        self.assertEqual(both.review.status, "infeasible")
        self.assertEqual([r.limit for r in both.review.returns], [0, 0])
        for limits, failed in [({}, [42, 56]), ({42: 5}, [56]), ({42: 4, 56: 12}, [42]),
                               ({42: 5, 56: 11}, [56]), ({42: 5, 56: 12}, [])]:
            trial = check(self.day, proposal, absent=7, overtime=limits)
            self.assertEqual([(i.technician, i.code) for i in trial.issues], [(t, "overtime") for t in failed])
        both.overtime_needed.clear()
        self.assertEqual(both.overtime_needed, {42: 5, 56: 12})

    def test_independent_check_must_accept_the_exact_request(self):
        def refuse(day, proposal, **kwargs):
            if "overtime" in kwargs:
                self.assertEqual(kwargs.pop("overtime"), {42: 5})
            return check(day, proposal, **kwargs)

        with patch("planner.day.recovery.check", side_effect=refuse):
            with self.assertRaisesRegex(RuntimeError, "rejected the overtime request"):
                recover(self.day, absent=7, consider_overtime={42: 30})

    def test_equal_minutes_favor_less_start_movement(self):
        data = read()
        data["technicians"][1]["shift"][1] = "15:38"
        # Either visit alone now needs 12 minutes. Only R2 keeps its original start.
        result = recover(parse_day(data), absent=7, consider_overtime={42: 12, 56: 12})
        self.assertEqual([o.overtime_needed for o in result.requests], [{42: 12, 56: 12}, {56: 12}])

    def test_overrun_can_require_extra_time_just_to_get_home(self):
        for finish, minutes in [("15:35", 0), ("15:36", 1), ("15:40", 5), ("15:45", 10)]:
            event = ("R3", finish)
            regular = recover(self.day, overrun=event)
            result = recover(self.day, overrun=event, consider_overtime={42: 10})
            self.assertEqual((result.options, result.conflicts), (regular.options, regular.conflicts))
            if not minutes:
                self.assertEqual(result.options[0].review.status, "complete")
                self.assertFalse(result.requests)
                continue
            self.assertFalse(result.options)
            self.assertEqual([i.code for i in result.conflicts], ["overtime"])
            request, = result.requests
            self.assertEqual(request.overtime_needed, {42: minutes})
            self.assertEqual(request.review.changes, ())
            self.assertEqual(request.review.uncovered, ())
            short = recover(self.day, overrun=event, consider_overtime={42: minutes - 1})
            self.assertFalse(short.requests)

    def test_more_time_cannot_override_locks_skills_or_windows(self):
        team = parse_day(read(ROOT / "cases/team-day.json"))
        for day, event, caps in [
            (self.day, {"overrun": ("R3", "15:46")}, {42: 40}),
            (team, {"absent": 27}, {14: 60, 38: 60}),
            (team, {"absent": 38}, {14: 60, 27: 60}),
            (team, {"overrun": ("V101", "13:01")}, {14: 60, 27: 60, 38: 60}),
        ]:
            with self.subTest(event=event):
                self.assertEqual(recover(day, **event, consider_overtime=caps), recover(day, **event))

    def test_return_includes_service_past_shift_end_and_the_drive(self):
        data = read()
        data["technicians"][1]["shift"][1] = "15:30"
        day = parse_day(data)
        # Five more minutes on site, then ten to reach the depot.
        event = ("R3", "15:35")
        self.assertFalse(recover(day, overrun=event, consider_overtime={42: 14}).requests)
        request, = recover(day, overrun=event, consider_overtime={42: 15}).requests
        self.assertEqual(request.overtime_needed, {42: 15})

    def test_caps_must_name_working_technicians_and_end_today(self):
        for caps in [False, {42: True}, {42: -1}, {42: 1.5}, {99: 1}, {7: 20}, {42: 495}, {"42": 5}]:
            with self.subTest(caps=caps), self.assertRaises(ValueError):
                recover(self.day, absent=7, consider_overtime=caps)
        result = recover(self.day, absent=7, consider_overtime={42: 494})
        self.assertEqual(result.requests[0].overtime_needed, {42: 5})


class CommandTests(unittest.TestCase):
    def command(self, *args, day=LATE):
        return subprocess.run([sys.executable, "-m", "planner.day", day, *args],
                              cwd=ROOT, capture_output=True, text=True)

    def test_compare_without_treating_a_request_as_approved(self):
        result = self.command("--absent", "7", "--recover", "--consider-overtime", "42", "10",
                              "--consider-overtime", "56", "15")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertLess(result.stdout.index("PARTIAL | 2/4"), result.stdout.index("Overtime comparison"))
        for text in ["R1 uncovered | Hall | needs rescheduling", "IF APPROVED | 17 min total overtime | 4/4",
                     "net gain 2 | newly covered R1, R2", "Tech 42 needs 5 min", "Tech 56 needs 12 min",
                     "IF APPROVED | 5 min total overtime | 3/4", "No overtime approved."]:
            self.assertIn(text, result.stdout)
        self.assertNotIn("COMPLETE", result.stdout)

    def test_show_displaced_work_and_net_gain(self):
        # R3 now overlaps both repairs. Replacing it with R1 and R2 gains just one visit.
        data = read()
        data["technicians"][1]["shift"][1] = "16:20"
        data["visits"][1]["required_skill"] = "motor"
        data["visits"][2].update(start="15:25", duration_minutes=45,
                                 customer_window=["15:25", "16:10"], locked=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "overlap.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = self.command("--absent", "7", "--recover", "--consider-overtime", "42", "22", day=path)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("net gain 1 | newly covered R1, R2", result.stdout)
        self.assertIn("Newly uncovered | R3", result.stdout)

    def test_regular_status_controls_exit_code(self):
        for event, code, message in [
            (("--overrun", "R3", "15:35"), 0, "Regular shifts already cover all visits"),
            (("--overrun", "R3", "15:40"), 1, "Restores a plan"),
            (("--overrun", "R3", "15:41"), 1, "Fixed commitments still cannot be met"),
            (("--absent", "7"), 1, "No additional visits"),
        ]:
            cap = "4" if event[0] == "--absent" else "5"
            result = self.command(*event, "--recover", "--consider-overtime", "42", cap)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertIn(message, result.stdout)

    def test_caps_require_recovery_and_cannot_double_as_authorization(self):
        for args in [(), ("--check", "other.json"), ("--recover", "--consider-overtime", "42", "5"),
                     ("--recover", "--overtime-limit", "42", "5")]:
            result = self.command("--absent", "7", "--consider-overtime", "42", "10", *args)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
