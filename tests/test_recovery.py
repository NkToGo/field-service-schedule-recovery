import itertools
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from planner.day import parse_day
from planner.day.check import check
from planner.day.recovery import recover

ROOT = Path(__file__).resolve().parents[1]
HALL = ROOT / "cases/hall-repair.json"
TEAM = ROOT / "cases/team-day.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tiny():
    return {
        "now": "12:00", "depot": "D",
        "technicians": [
            {"id": n, "skills": ["pump"], "location": "D", "shift": ["12:00", "12:09"]}
            for n in (1, 2, 3)
        ],
        "visits": [
            {"id": "A", "location": "X", "technician": 1, "start": "12:03", "locked": False,
             "customer_window": ["12:01", "12:06"], "duration_minutes": 2, "required_skill": "pump"},
            {"id": "B", "location": "Y", "technician": 2, "start": "12:03", "locked": False,
             "customer_window": ["12:01", "12:06"], "duration_minutes": 2, "required_skill": "pump"},
            {"id": "C", "location": "D", "technician": 3, "start": "12:06", "locked": True,
             "customer_window": ["12:06", "12:08"], "duration_minutes": 2, "required_skill": "pump"},
        ],
        "travel_minutes": {
            "D": {"D": 0, "X": 1, "Y": 1},
            "X": {"D": 2, "X": 0, "Y": 1},
            "Y": {"D": 1, "X": 2, "Y": 0},
        },
    }


class RecoveryTests(unittest.TestCase):
    def test_two_repairs_rank_disruption_before_travel_and_recheck(self):
        day = parse_day(read(HALL))
        with patch("planner.day.recovery.check", wraps=check) as validator:
            result = recover(day, absent=11)
        self.assertEqual(validator.call_count, 2)
        self.assertFalse(result.conflicts)
        first, second = result.options
        self.assertEqual([(o.plan.changed, o.plan.start_change_minutes, o.plan.drive_minutes)
                          for o in result.options], [(1, 10, 70), (2, 5, 65)])
        self.assertEqual([(m.visit, m.proposed.technician, m.proposed.start)
                          for m in first.review.changes], [("P1", 33, 790)])
        self.assertEqual([(m.visit, m.proposed.technician, m.proposed.start)
                          for m in second.review.changes], [("P1", 22, 780), ("P3", 22, 825)])
        for option in result.options:
            proposal = option.proposal()
            self.assertEqual(option.review.status, "complete")
            self.assertEqual(check(day, proposal, absent=11), option.review)
            proposal["assignments"].clear()
            self.assertEqual(len(option.proposal()["assignments"]), 4)
        self.assertEqual(day, parse_day(read(HALL)))

    def test_overrun_keeps_active_work_and_shifts_only_the_needed_visit(self):
        day = parse_day(read(HALL))
        first = recover(day, overrun=("P2", "13:30")).options[0]
        move, = first.review.changes
        self.assertEqual((move.visit, move.proposed.technician, move.proposed.start), ("P3", 22, 830))
        self.assertEqual(first.plan.start_change_minutes, 10)
        self.assertIn({"visit": "P2", "technician": 22, "start": "12:20"},
                      first.proposal()["assignments"])

    def test_partial_plan_explicitly_accounts_for_uncovered_work(self):
        day = parse_day(read(TEAM))
        option, = recover(day, absent=38).options
        self.assertEqual(option.proposal(), read(ROOT / "cases/market-uncovered.json"))
        self.assertEqual(option.review.status, "partial")
        self.assertEqual(option.review.uncovered, ("V301",))
        self.assertEqual(len(option.plan.stops), 5)

    def test_locked_visits_and_current_work_cannot_be_sacrificed(self):
        day = parse_day(read(TEAM))
        unchanged = recover(day, overrun=("V101", "13:00")).options[0]
        self.assertEqual(unchanged.plan.changed, 0)
        for event, conflicts in [
            ({"absent": 27}, [("V202", "absent")]),
            ({"overrun": ("V101", "13:01")}, [("V102", "travel")]),
            ({"overrun": ("V101", "13:25")}, [("V101", "window"), ("V102", "overlap")]),
        ]:
            with self.subTest(event=event):
                result = recover(day, **event)
                self.assertFalse(result.options)
                self.assertTrue(all(i.locked for i in result.conflicts))
                self.assertEqual([(i.visit, i.code) for i in result.conflicts], conflicts)

    def test_exact_return_cutoff_and_missing_skill(self):
        data = read(HALL)
        staff = data["technicians"]
        staff[1]["skills"] = ["pump"]
        staff[2]["shift"][1] = "14:35"
        result = recover(parse_day(data), absent=11)
        self.assertEqual(result.options[0].review.status, "complete")
        # Without the Gate visit, the earliest return from the Hall is 13:52.
        data["visits"].pop()
        del data["travel_minutes"]["Gate"]
        for row in data["travel_minutes"].values():
            del row["Gate"]
        staff[2]["shift"][1] = "13:52"
        self.assertEqual(recover(parse_day(data), absent=11).options[0].review.status, "complete")
        staff[2]["shift"][1] = "13:51"
        partial, = recover(parse_day(data), absent=11).options
        self.assertEqual(partial.review.uncovered, ("P1",))

    def test_checker_disagreement_never_publishes_an_option(self):
        day = parse_day(read(HALL))
        with patch("planner.day.recovery.check") as validator:
            validator.return_value.issues = ("rejected",)
            with self.assertRaisesRegex(RuntimeError, "independent schedule check"):
                recover(day, absent=11)

    def test_intermediate_visit_can_make_a_locked_stop_reachable(self):
        data = tiny()
        # A is in progress on 3. After the overrun, X-D alone takes too long.
        # Serving B on the way takes 1 + 2 + 1 minutes and reaches C exactly.
        data["technicians"][2].update(location="X", shift=["11:50", "12:09"])
        data["visits"][0].update(technician=3, start="11:59", customer_window=["11:50", "12:05"],
                                 locked=True)
        data["travel_minutes"]["X"]["D"] = 5
        day = parse_day(data)
        option, = recover(day, overrun=("A", "12:02")).options
        self.assertEqual(option.plan.stops, ((3, "A", 719), (3, "B", 723), (3, "C", 726)))
        self.assertEqual(option.review.status, "complete")

    def test_event_and_size_limits_reject_without_truncating(self):
        day = parse_day(read(HALL))
        for args in [{}, {"absent": 22}, {"absent": 99}, {"absent": 11, "overrun": ("P2", "13:30")}]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                recover(day, **args)
        for staff, count, flexible in [(5, 3, 2), (3, 9, 2), (3, 5, 5), (4, 8, 4)]:
            data = tiny()
            data["technicians"] = [dict(data["technicians"][0], id=i) for i in range(staff)]
            data["visits"] = [
                dict(data["visits"][0], id=str(i), technician=1, location="D",
                     duration_minutes=1, start=f"12:0{i}", customer_window=["12:00", "12:09"],
                     locked=i >= flexible) for i in range(count)
            ]
            data["travel_minutes"] = {"D": {"D": 0}}
            day = parse_day(data)
            if staff == 4:
                self.assertEqual(len(recover(day, absent=0).options), 3)
            else:
                with self.assertRaisesRegex(ValueError, "at most"):
                    recover(day, absent=0)

    def test_compare_every_start_and_assignment_on_a_nine_minute_shift(self):
        # Independent arithmetic in minutes after noon. Both visits last two minutes.
        # Technician 3 must be back at D by minute 6 for C. Technician 2 has until 9.
        data = tiny()
        drive = data["travel_minutes"]
        best = {}
        for a, b, x, y in itertools.product((2, 3), (2, 3), range(1, 5), range(1, 5)):
            travel = 0
            routes = []
            for tech, deadline in ((2, 9), (3, 6)):
                time, site = 0, "D"
                jobs = sorted((t, loc, name) for n, t, loc, name in [(a, x, "X", "A"), (b, y, "Y", "B")]
                              if n == tech)
                for start, destination, name in jobs:
                    leg = drive[site][destination]
                    if time + leg > start:
                        break
                    routes.append((tech, name, 720 + start))
                    time, site = start + 2, destination
                    travel += leg
                else:
                    travel += drive[site]["D"]
                    if time + drive[site]["D"] <= deadline:
                        continue
                break
            else:
                changes = 1 + int(b != 2 or y != 3)
                score = (changes, abs(x - 3) + abs(y - 3), travel, tuple(routes + [(3, "C", 726)]))
                best[a, b] = min(score, best.get((a, b), score))
        self.assertEqual(len(best), 3)
        plans = recover(parse_day(data), absent=1).options
        self.assertEqual([(o.plan.changed, o.plan.start_change_minutes, o.plan.drive_minutes, o.plan.stops)
                          for o in plans], sorted(best.values()))
        self.assertEqual(plans[0].review.changes[0].proposed.start, 722)
        data["technicians"].reverse()
        data["visits"].reverse()
        self.assertEqual(recover(parse_day(data), absent=1).options, plans)

    def test_travel_breaks_ties_before_technician_id(self):
        data = tiny()
        data["visits"] = data["visits"][:1]
        data["technicians"][1]["location"] = "Y"
        # Tech 2 travels Y-X-D (4 minutes), tech 3 travels D-X-D (3 minutes).
        # When 2 is idle, include the one-minute trip Y-D in the second option.
        self.assertEqual([o.plan.drive_minutes for o in recover(parse_day(data), absent=1).options],
                         [4, 4])
        first = recover(parse_day(data), absent=1).options[0]
        self.assertEqual(first.plan.stops[0].technician, 2)
        data["travel_minutes"]["Y"]["X"] = 3
        first = recover(parse_day(data), absent=1).options[0]
        self.assertEqual(first.plan.stops[0].technician, 3)


class CommandTests(unittest.TestCase):
    def command(self, day, *args):
        return subprocess.run([sys.executable, "-m", "planner.day", day, "--recover", *args],
                              cwd=ROOT, capture_output=True, text=True)

    def test_compare_and_report_gaps_or_conflicts(self):
        complete = self.command(HALL, "--absent", "11")
        self.assertEqual(complete.returncode, 0, complete.stderr)
        self.assertIn("1. COMPLETE | 4/4 visits covered", complete.stdout)
        self.assertIn("Tech 33 at 13:10", complete.stdout)
        self.assertIn("2. COMPLETE", complete.stdout)
        self.assertIn("No assignments changed. No overtime approved.", complete.stdout)
        partial = self.command(TEAM, "--absent", "38")
        self.assertEqual(partial.returncode, 1)
        self.assertIn("PARTIAL | 5/6", partial.stdout)
        self.assertIn("V301 uncovered", partial.stdout)
        blocked = self.command(TEAM, "--overrun", "V101", "13:01")
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("BLOCKED", blocked.stdout)
        self.assertIn("V102 [LOCKED]", blocked.stdout)

    def test_invalid_requests_do_not_print_options(self):
        for args in [(), ("--absent", "11", "--check", "other.json"),
                     ("--absent", "11", "--overtime-limit", "33", "10")]:
            result = self.command(HALL, *args)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
