"""Compare all published recovery options with whole-timetable enumeration."""

import json
import unittest
from itertools import product
from pathlib import Path

from planner.day import parse_day
from planner.day.recovery import recover
from scripts.recovery_reference import Schedule, exhaustive

CASES = Path(__file__).resolve().parents[1] / "cases"


def clock(offset):
    """Short examples use minutes relative to noon."""
    hour, minute = divmod(720 + offset, 60)
    return f"{hour:02}:{minute:02}"


def technician(number, start, end, site="D", motor=True):
    return {"id": number, "location": site, "shift": [clock(start), clock(end)],
            "skills": ["pump", "motor"] if motor else ["pump"]}


def job(name, number, site, start, duration, window, *, locked=False, skill="pump"):
    return {"id": name, "technician": number, "location": site, "start": clock(start),
            "duration_minutes": duration, "customer_window": list(map(clock, window)),
            "locked": locked, "required_skill": skill}


def snapshot(staff, visits, return_from_x):
    return {
        "now": "12:00", "depot": "D", "technicians": staff, "visits": visits,
        "travel_minutes": {
            "D": {"D": 0, "X": 1, "Y": 2},
            "X": {"D": return_from_x, "X": 0, "Y": 1},
            "Y": {"D": 1, "X": 2, "Y": 0},
        },
    }


def observed(option):
    plan = option.plan
    return Schedule(tuple(map(tuple, plan.stops)), tuple(sorted(option.review.uncovered)),
                    plan.changed, plan.start_change_minutes, plan.drive_minutes,
                    tuple((r.technician, r.back) for r in option.review.returns),
                    tuple(sorted(option.overtime_needed.items())))


class ExhaustiveRecoveryTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.scenarios = 0
        self.combinations = 0

    def compare(self, data, *, fixed_issues=(), **event):
        regular, requests, count = exhaustive(data, **event)
        self.scenarios += 1
        self.combinations += count
        day = parse_day(data)
        actual = recover(day, **event)
        self.assertEqual(list(map(observed, actual.options)), regular)
        self.assertEqual(list(map(observed, actual.requests)), requests)
        self.assertEqual(bool(actual.conflicts), not regular)
        self.assertCountEqual([(i.technician, i.visit, i.code) for i in actual.conflicts],
                              fixed_issues if not regular else ())
        for option in actual.options + actual.requests:
            self.assertTrue(all(r.limit == 0 for r in option.review.returns))
            self.assertCountEqual([(i.technician, i.code) for i in option.review.issues],
                                  [(n, "overtime") for n in option.overtime_needed])
        if event.get("consider_overtime"):
            baseline = recover(day, absent=event.get("absent"), overrun=event.get("overrun"))
            self.assertEqual(actual.options, baseline.options)
            self.assertEqual(actual.conflicts, baseline.conflicts)
            self.assertFalse(baseline.requests)

    def test_absence(self):
        # A and B lose their technician. C can move. L must stay at the depot.
        limits = ({}, {4: 2}, {9: 2}, {4: 3, 9: 1})
        for end, site, motor, home, caps in product((5, 7, 9), ("D", "Y"), (False, True), (1, 3), limits):
            with self.subTest(end=end, site=site, motor=motor, home=home, caps=caps):
                staff = [technician(9, 0, 8), technician(0, 0, 9), technician(4, 1, end, site, motor)]
                visits = [
                    job("A", 0, "X", 1, 2, (0, 5)),
                    job("B", 0, "Y", 4, 2, (3, 8), skill="motor"),
                    job("C", 4, "Y", 3, 1, (2, 5)),
                    job("L", 9, "D", 5, 1, (4, 7), locked=True),
                ]
                self.compare(snapshot(staff, visits, home), absent=0, consider_overtime=caps)
        self.assertEqual((self.scenarios, self.combinations), (96, 42_336))

    def test_overrun(self):
        # After service at X, going via A takes three minutes including the work.
        # A direct drive to the depot takes either two or five minutes.
        for end, lock, home, finish, caps in product((6, 8), (False, True), (2, 5), range(2, 9),
                                                    ({}, {4: 2, 9: 1})):
            with self.subTest(end=end, lock=lock, home=home, finish=finish, caps=caps):
                staff = [technician(4, -5, 9, "X"), technician(9, 0, end)]
                visits = [
                    job("R", 4, "X", -2, 3, (-2, 7), locked=True),
                    job("A", 9, "Y", 3, 1, (2, 6)),
                    job("B", 4, "D", 8, 1, (6, 11)),
                    job("C", 9, "D", 5, 1, (4, 8), skill="motor"),
                ]
                if lock:
                    visits.append(job("L", 4, "D", 6, 1, (6, 7), locked=True))

                # When no regular assignment fits, the diagnostic uses only R and L.
                issues = []
                if finish > 7:
                    issues.append((4, "R", "window"))
                if lock and finish + home > 6:
                    issues.append((4, "L", "overlap" if finish > 6 else "travel"))
                if (not lock or finish >= 7) and finish + home > 9:
                    issues.append((4, None, "overtime"))
                self.compare(snapshot(staff, visits, home), fixed_issues=issues,
                             overrun=("R", clock(finish)), consider_overtime=caps)
        self.assertEqual((self.scenarios, self.combinations), (112, 99_792))

    def test_tied_allocations_at_the_size_limit(self):
        # With 0 absent, all three remaining technicians are locked at minute 3.
        # The third repair must move one minute. Many allocations tie on every cost.
        data = {
            "now": "12:00", "depot": "D", "travel_minutes": {"D": {"D": 0}},
            "technicians": [technician(n, 0, 8) for n in (10, 2, 0, 12)],
            "visits": [
                job("A", 0, "D", 0, 1, (0, 2)),
                job("B", 0, "D", 1, 1, (1, 3)),
                job("C", 0, "D", 3, 1, (3, 5)),
                job("D", 0, "D", 5, 1, (5, 7)),
                job("L", 2, "D", 3, 1, (3, 4), locked=True),
                job("M", 2, "D", 6, 1, (6, 7), locked=True),
                job("N", 10, "D", 3, 1, (3, 4), locked=True),
                job("P", 12, "D", 3, 1, (3, 4), locked=True),
            ],
        }
        self.compare(data, absent=0)
        self.compare(data, absent=2, fixed_issues=[(2, "L", "absent"), (2, "M", "absent")])
        self.assertEqual((self.scenarios, self.combinations), (2, 2 * 7 ** 4))

    def test_no_remaining_technician(self):
        data = {"now": "12:00", "depot": "D", "travel_minutes": {"D": {"D": 0}},
                "technicians": [technician(0, 0, 2)], "visits": [job("A", 0, "D", 0, 1, (0, 2))]}
        self.compare(data, absent=0)
        self.assertEqual((self.scenarios, self.combinations), (1, 1))

    def test_published_examples(self):
        for case, event in [
            ("hall-repair", dict(absent=11)),
            ("hall-repair", dict(overrun=("P2", "13:30"))),
            ("late-repairs", dict(absent=7, consider_overtime={42: 10, 56: 15})),
            ("late-repairs", dict(absent=7, consider_overtime={42: 4, 56: 12})),
            ("late-repairs", dict(overrun=("R3", "15:40"), consider_overtime={42: 5},
                                  fixed_issues=[(42, None, "overtime")])),
            ("team-day", dict(absent=38, consider_overtime={14: 20, 27: 20})),
            ("team-day", dict(overrun=("V101", "13:00"))),
            ("team-day", dict(overrun=("V101", "13:01"), fixed_issues=[(14, "V102", "travel")])),
        ]:
            with self.subTest(case=case, event=event):
                data = json.loads((CASES / f"{case}.json").read_text(encoding="utf-8"))
                self.compare(data, **event)
        self.assertEqual((self.scenarios, self.combinations), (8, 706_045))
