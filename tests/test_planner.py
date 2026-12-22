import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from planner import Option, plan
from scripts import verify_case

EXAMPLE = Path(__file__).resolve().parents[1] / "cases/pump-repair.json"


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class ComparisonTests(unittest.TestCase):
    def test_nearest_would_need_overtime_but_two_others_fit(self):
        data = example()
        result = plan(data)
        self.assertEqual(result.nearest_qualified.id, 21)
        self.assertEqual(result.options, (
            # 34 can use the five minutes of waiting to depart later.
            Option(34, 760, 765, 775, 780, 825, 840),
            # 57 becomes free at 12:50 and has a shorter return journey.
            Option(57, 770, 775, 790, 790, 835, 845),
        ))
        self.assertEqual(set(result.excluded), {21, 62, 85})
        self.assertIn("10 min overtime", result.excluded[21][0])
        self.assertIn("missing skill", result.excluded[62][0])
        self.assertIn("unavailable", result.excluded[85][0])
        self.assertEqual(data, example())

    def test_last_minute_and_first_miss(self):
        last = plan(example(), earliest="12:55")
        self.assertEqual(last.options, (Option(57, 775, 775, 795, 795, 840, 850),))
        missed = plan(example(), earliest="12:56")
        self.assertFalse(missed.options)
        self.assertIn("1 min past customer window", missed.excluded[57][0])
        self.assertEqual(len(missed.excluded), 5)

    def test_return_must_fit_the_same_free_period(self):
        data = example()
        tech = data["technicians"][2]
        tech["availability"] = [["12:50", "14:04"], ["14:05", "16:00"]]
        reasons = plan(data).excluded[57]
        self.assertIn("back 14:05 (1 min past availability)", reasons[0])
        self.assertIn("past customer window", reasons[1])
        tech["availability"] = [["12:50", "14:05"]]
        self.assertEqual(plan(data).options[-1], Option(57, 770, 770, 790, 790, 835, 845))

    def test_multiple_free_periods_and_an_earlier_request_than_shift_start(self):
        data = example()
        tech = data["technicians"][2]
        tech["availability"] = [["11:00", "12:20"], ["08:00", "09:15"]]
        data["technicians"] = [tech]
        data["customer_window"] = ["07:00", "14:00"]
        result = plan(data, earliest="07:00")
        self.assertEqual(result.options, (
            Option(57, 480, 480, 500, 500, 545, 555),
            Option(57, 660, 665, 680, 680, 725, 735),
        ))
        self.assertFalse(result.excluded)
        self.assertFalse(plan(data, earliest="12:20").options)

    def test_skill_is_exact_and_ties_do_not_depend_on_roster_order(self):
        data = example()
        tech = data["technicians"][1]
        data["technicians"] = [
            dict(tech, id=8), dict(tech, id=3), dict(tech, id=2, availability=[]),
            dict(tech, id=1, skills=["Pump", "pumps"], outbound_minutes=0),
        ]
        for _ in range(2):
            result = plan(data)
            self.assertEqual(result.nearest_qualified.id, 2)
            self.assertEqual([o.technician for o in result.options], [3, 8])
            self.assertEqual(list(result.excluded), [1, 2])
            data["technicians"].reverse()

    def test_empty_and_unqualified_rosters(self):
        data = example()
        for roster in ([], [data["technicians"][3]]):
            result = plan(dict(data, technicians=roster))
            self.assertIsNone(result.nearest_qualified)
            self.assertFalse(result.options)
            self.assertEqual(len(result.excluded), len(roster))

    def test_return_after_midnight_is_excluded_and_labeled(self):
        data = example()
        data["technicians"][0]["return_minutes"] = 620
        self.assertIn("back 00:05 (+1d) (605 min overtime)", plan(data).excluded[21][0])

    def test_customer_availability_and_shift_can_all_be_missed(self):
        data = example()
        data["technicians"][0]["availability"] = [["12:40", "13:50"]]
        reason = plan(data, earliest="13:11").excluded[21][0]
        self.assertIn("finish 14:01 (1 min past customer window)", reason)
        self.assertIn("back 14:26 (36 min past availability, 26 min overtime)", reason)

    def test_matches_independent_task_1181_for_every_departure(self):
        case = verify_case.load_evidence()
        data = {
            "earliest_departure": "07:30",
            "required_skill": case["required_skill"],
            "duration_minutes": case["duration_minutes"],
            "customer_window": case["customer_window"],
            "technicians": [
                dict(t, skills=[case["required_skill"]], availability=[t["shift"]])
                for t in case["qualified_regulars"]
            ],
        }
        for minute in range(450, 931):
            time = verify_case.clock(minute)
            visits = verify_case.compare(case, time)
            result = plan(data, earliest=time)
            self.assertEqual(result.nearest_qualified.id, 593)
            self.assertEqual(
                [(o.technician, o.depart, o.start, o.finish, o.back) for o in result.options],
                [(v.technician, minute, v.start, v.finish, v.back) for v in visits if v.fits],
                time,
            )
            self.assertEqual(set(result.excluded), {v.technician for v in visits if not v.fits}, time)
            if time == "12:40":
                self.assertIn("back 15:33 (3 min overtime)", result.excluded[68][0])
                self.assertIn("back 16:37 (67 min overtime)", result.excluded[558][0])


class ExhaustiveTests(unittest.TestCase):
    def test_every_free_minute_pattern_on_a_six_minute_shift(self):
        # Independent oracle: try every departure and service start, then
        # check each occupied minute, without calculating a latest departure.
        shift = range(1, 7)
        for mask in range(1 << len(shift)):
            free = {m for m in shift if mask & (1 << (m - 1))}
            periods = [[f"00:0{m}", f"00:0{m + 1}"] for m in sorted(free)]
            for earliest, opens, duration, out, back in itertools.product(
                (0, 3), (0, 4), (1, 2), range(3), range(3)
            ):
                data = {
                    "earliest_departure": f"00:0{earliest}",
                    "required_skill": "A",
                    "duration_minutes": duration,
                    "customer_window": [f"00:0{opens}", "00:06"],
                    "technicians": [{
                        "id": 1, "skills": ["A"], "shift": ["00:01", "00:07"],
                        "availability": periods, "outbound_minutes": out, "return_minutes": back,
                    }],
                }
                expected = set()
                for depart in range(earliest, 7):
                    for start in range(opens, 6):
                        if depart + out > start or start + duration > 6:
                            continue
                        occupied = range(depart, start + duration + back)
                        if free.issuperset(occupied):
                            expected.add(depart)
                result = plan(data)
                actual = [
                    minute for trip in result.options
                    for minute in range(trip.depart, trip.latest_departure + 1)
                ]
                self.assertEqual(actual, sorted(expected), data)
                self.assertEqual(1 in result.excluded, not expected, data)


class InputTests(unittest.TestCase):
    def test_every_field_is_required_even_on_an_unavailable_technician(self):
        for index in (None, -1):
            original = example()
            fields = original if index is None else original["technicians"][index]
            for key in fields:
                data = example()
                row = data if index is None else data["technicians"][index]
                del row[key]
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                    plan(data)

    def test_invalid_facts_reject_the_whole_comparison(self):
        for fields, target in [
            ({
                "earliest_departure": ["9:00", "12:60", "24:00", None],
                "required_skill": ["", " ", " pump", []],
                "duration_minutes": [0, -1, True, 1.5, "45"],
                "customer_window": [[], ["07:00"], ["12:00", "12:00"], ["22:00", "01:00"]],
                "technicians": [None, {}, [False]],
                "unexpected": ["ignored?"],
            }, "request"),
            ({
                "id": [False, -1, "21", 34],
                "skills": ["pump", [""], [None], ["pump\n"]],
                "shift": [["06:00", "06:00"], ["07:00", "04:00"]],
                "availability": [
                    True, None, ["12:00", "14:00"], [["12:00", "11:00"]],
                    [["05:59", "14:00"]], [["12:40", "14:01"]],
                    [["12:00", "13:00"], ["12:59", "14:00"]],
                ],
                "outbound_minutes": [False, -2, 1.2],
                "return_minutes": [None, -1, "5"],
                "overtime_approved": [True],
            }, "technician"),
        ]:
            for key, values in fields.items():
                for value in values:
                    data = example()
                    row = data if target == "request" else data["technicians"][0]
                    row[key] = value
                    with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                        plan(data)


class CommandTests(unittest.TestCase):
    def run_planner(self, case, *args):
        return subprocess.run(
            [sys.executable, "-m", "planner", str(case), *args],
            cwd=EXAMPLE.parents[1], capture_output=True, text=True,
        )

    def test_comparison_and_no_fit_are_both_valid_results(self):
        normal = self.run_planner(EXAMPLE)
        self.assertEqual(normal.returncode, 0, normal.stderr)
        self.assertIn("Nearest qualified: 21 (5 min out) - excluded", normal.stdout)
        self.assertIn("12:40-12:45", normal.stdout)
        self.assertIn("12:50-12:55", normal.stdout)
        self.assertIn("10 min overtime", normal.stdout)
        last = self.run_planner(EXAMPLE, "--earliest", "12:55")
        self.assertIn("12:55 only", last.stdout)
        missed = self.run_planner(EXAMPLE, "--earliest", "12:56")
        self.assertEqual(missed.returncode, 0, missed.stderr)
        self.assertIn("No feasible replacement", missed.stdout)
        self.assertIn("No assignment made. No overtime approved.", missed.stdout)

    def test_bad_input_never_prints_a_partial_result(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.json"
            for raw, message in [
                ('{"availability": [], "availability": []}', "duplicate JSON field"),
                ("{", "line 1"),
                ("null", "request must be an object"),
                ("{}", "missing"),
            ]:
                path.write_text(raw, encoding="utf-8")
                result = self.run_planner(path)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, "")
