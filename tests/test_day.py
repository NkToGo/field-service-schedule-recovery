import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

from planner.day import forecast, parse_day

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "cases/team-day.json"


def example():
    return json.loads(CASE.read_text(encoding="utf-8"))


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.day = parse_day(example())
        self.original = forecast(self.day)

    def test_in_progress_idle_and_later_shift(self):
        self.assertEqual(self.day.now, 760)
        self.assertEqual([r.technician.id for r in self.original], [14, 27, 38])
        self.assertEqual([r.ready for r in self.original], [775, 760, 780])
        self.assertEqual([r.back for r in self.original], [900, 901, 845])
        for route in self.original:
            for stop in route.visits:
                self.assertEqual((stop.start, stop.finish), (stop.visit.start, stop.visit.finish))
                self.assertFalse(stop.missed_lock)
                self.assertEqual(stop.past_window, 0)

    def test_absence_exposes_both_uncovered_visits_and_preserves_lock(self):
        changed = forecast(self.day, absent=27)
        self.assertEqual(changed[::2], self.original[::2])
        absent = changed[1]
        self.assertEqual((absent.ready, absent.back, absent.overtime), (None, None, None))
        self.assertEqual([s.visit.id for s in absent.visits], ["V201", "V202"])
        self.assertEqual([s.missed_lock for s in absent.visits], [False, True])
        for stop in absent.visits:
            self.assertEqual((stop.start, stop.finish, stop.past_window), (None, None, None))
        self.assertTrue(absent.visits[1].visit.locked)
        self.assertEqual(forecast(self.day), self.original)

    def test_original_waiting_time_absorbs_small_overruns(self):
        exact = forecast(self.day, overrun=("V101", "13:00"))[0]
        self.assertEqual(exact.visits[1:], self.original[0].visits[1:])
        late = forecast(self.day, overrun=("V101", "13:01"))[0]
        self.assertTrue(late.visits[1].missed_lock)
        self.assertEqual(late.visits[1].start, 796)
        self.assertEqual(late.visits[1].past_window, 0)
        self.assertEqual(late.visits[2], self.original[0].visits[2])

    def test_visit_starting_now_is_upcoming_and_requires_arrival(self):
        data = example()
        data["technicians"][1]["location"] = "School"
        data["visits"][3].update(start="12:40", customer_window=["12:40", "13:10"])
        day = parse_day(data)
        self.assertEqual(forecast(day)[1].visits[0].start, day.now)
        self.assertIsNone(forecast(day, absent=27)[1].visits[0].start)
        with self.assertRaisesRegex(ValueError, "in progress"):
            forecast(day, overrun=("V201", "13:15"))
        data["technicians"][1]["location"] = "Depot"
        with self.assertRaisesRegex(ValueError, "earliest 12:52"):
            parse_day(data)

    def test_delay_crosses_two_drives_customer_windows_and_return_cutoff(self):
        changed = forecast(self.day, overrun=("V101", "13:25"))
        route = changed[0]
        self.assertEqual(route.ready, 805)
        self.assertEqual([(v.start, v.finish) for v in route.visits],
                         [(735, 805), (820, 850), (860, 905)])
        self.assertEqual([v.past_window for v in route.visits], [5, 10, 5])
        self.assertEqual([v.missed_lock for v in route.visits], [False, True, False])
        self.assertEqual((route.back, route.overtime), (920, 5))
        self.assertEqual(changed[1:], self.original[1:])
        self.assertEqual(forecast(self.day), self.original)
        for finish, minutes in [("13:20", 0), ("13:21", 1)]:
            route = forecast(self.day, overrun=("V101", finish))[0]
            self.assertEqual(route.visits[-1].past_window, minutes)
            self.assertEqual(route.overtime, minutes)

    def test_data_is_detached_immutable_and_order_independent(self):
        data = example()
        data["technicians"].reverse()
        data["visits"].reverse()
        day = parse_day(data)
        self.assertEqual(day, self.day)
        data["visits"].clear()
        data["technicians"][0]["skills"].clear()
        data["travel_minutes"]["Mill"]["Clinic"] = 99
        self.assertEqual(day, self.day)
        with self.assertRaises(TypeError):
            day.travel_minutes["Mill"]["Clinic"] = 22
        with self.assertRaises(FrozenInstanceError):
            day.visits[1].locked = False

    def test_invalid_disruptions_do_not_change_the_schedule(self):
        for event in [
            {"absent": True}, {"absent": 999}, {"absent": 14},
            {"absent": 27, "overrun": ("V101", "13:10")},
            {"overrun": ("V101",)}, {"overrun": ("unknown", "13:20")},
            {"overrun": ("V201", "13:45")}, {"overrun": ("V101", "12:55")},
            {"overrun": ("V101", "12:50")}, {"overrun": ("V101", "24:00")},
        ]:
            with self.subTest(event=event), self.assertRaises(ValueError):
                forecast(self.day, **event)
        self.assertEqual(forecast(self.day), self.original)


class InputTests(unittest.TestCase):
    def test_idle_technician_still_needs_time_to_get_back(self):
        data = example()
        data["technicians"].append({"id": 0, "location": "Clinic", "skills": [],
                                    "shift": ["07:00", "12:52"]})
        day = parse_day(data)
        route = forecast(day)[0]
        self.assertEqual(route.visits, ())
        self.assertEqual(route.back, day.now + 12)
        self.assertIsNone(forecast(day, absent=0)[0].back)
        data["technicians"][-1]["shift"][1] = "12:51"
        with self.assertRaisesRegex(ValueError, "after shift end"):
            parse_day(data)

    def test_missing_and_extra_fields(self):
        for path in [(), ("technicians", 0), ("visits", 0), ("travel_minutes",), ("travel_minutes", "Depot")]:
            obj = example()
            for name in path:
                obj = obj[name]
            for key in [*obj, "unexpected"]:
                data = example()
                row = data
                for name in path:
                    row = row[name]
                if key == "unexpected":
                    row[key] = True
                else:
                    del row[key]
                with self.subTest(path=path, key=key), self.assertRaises(ValueError):
                    parse_day(data)

    def test_reject_inconsistent_schedule_and_types(self):
        for path, invalid, message in [
            (("now",), "9:00", "HH:MM"),
            (("technicians",), [], "team member"),
            (("technicians", 0, "id"), 27, "duplicate technician"),
            (("technicians", 0, "location"), "Depot", "in progress"),
            (("technicians", 1, "shift"), ["08:00", "12:40"], "no shift"),
            (("technicians", 2, "shift"), ["13:01", "17:00"], "cannot start"),
            (("technicians", 2, "location"), " ", "name"),
            (("visits", 1, "id"), "V101", "duplicate visit"),
            (("visits", 0, "technician"), 99, "unknown technician"),
            (("visits", 0, "technician"), True, "integer"),
            (("visits", 0, "locked"), 1, "boolean"),
            (("visits", 0, "locked"), False, "in progress"),
            (("visits", 0, "required_skill"), "Pump", "requires skill"),
            (("visits", 0, "duration_minutes"), 0, "integer"),
            (("visits", 0, "duration_minutes"), 25, "already finished"),
            (("visits", 1, "duration_minutes"), 46, "customer window"),
            (("visits", 2, "duration_minutes"), 45.0, "integer"),
            (("visits", 2, "customer_window"), ["14:01", "15:00"], "customer window"),
            (("travel_minutes", "Clinic", "Clinic"), 1, "zero travel"),
            (("travel_minutes", "Market", "Depot"), -1, "integer"),
            (("travel_minutes", "School", "Market"), False, "integer"),
            (("travel_minutes", "School", "Mill"), 1440, "less than a day"),
        ]:
            data = example()
            row = data
            for name in path[:-1]:
                row = row[name]
            row[path[-1]] = invalid
            with self.subTest(path=path, invalid=invalid), self.assertRaisesRegex(ValueError, message):
                parse_day(data)

    def test_directed_legs_and_exact_return(self):
        data = example()
        data["travel_minutes"]["Mill"]["Clinic"] = 20
        data["travel_minutes"]["Market"]["Depot"] = 30
        self.assertEqual(forecast(parse_day(data))[0].back, 915)
        data["travel_minutes"]["Market"]["Depot"] = 31
        with self.assertRaisesRegex(ValueError, "after shift end"):
            parse_day(data)
        data["travel_minutes"]["Market"]["Depot"] = 30
        data["travel_minutes"]["Mill"]["Clinic"] = 21
        with self.assertRaisesRegex(ValueError, "V102.*13:16"):
            parse_day(data)

    def test_overlapping_work_even_at_the_same_site(self):
        for i, error in [(0, "overlapping"), (1, "cannot start")]:
            data = example()
            data["visits"].append(dict(data["visits"][i], id="extra"))
            with self.subTest(i=i), self.assertRaisesRegex(ValueError, error):
                parse_day(data)


class CommandTests(unittest.TestCase):
    def command(self, *args):
        return subprocess.run([sys.executable, "-m", "planner.day", *args],
                              cwd=ROOT, capture_output=True, text=True)

    def test_both_disruptions_preserve_planned_times(self):
        result = self.command(CASE, "--overrun", "V101", "13:25")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("13:15-13:45  13:40-14:10", result.stdout)
        self.assertIn("LOCK CONFLICT, start 25 min late", result.stdout)
        self.assertIn("5 min overtime required", result.stdout)
        result = self.command(CASE, "--absent", "27")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("LOCK CONFLICT, no cover", result.stdout)
        self.assertIn("No assignments changed. No overtime approved.", result.stdout)

    def test_invalid_input_never_prints_a_partial_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text('{"visits":[{"id":"a","id":"b"}]}', encoding="utf-8")
            for args, message in [((bad,), "duplicate JSON field"),
                                  ((CASE, "--absent", "14"), "in progress"),
                                  ((CASE, "--absent", "27", "--absent", "38"), "one disruption"),
                                  ((CASE, "--overrun", "V101", "13:00",
                                    "--overrun", "V101", "13:10"), "one disruption"),
                                  ((CASE, "--absent", "27", "--overrun", "V101", "13:10"), "not allowed")]:
                result = self.command(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(message, result.stderr)
