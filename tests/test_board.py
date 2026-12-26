import json
import re
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from planner import board, clock
from planner.day import forecast, parse_day
from planner.day.check import check
from planner.day.recovery import recover

SOURCE = Path(__file__).resolve().parents[1] / "cases/team-day.json"


def embedded(page, example="team-day"):
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page)[1])[example]


class BoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        page = board.render()
        cls.data = embedded(page)
        cls.hall = embedded(page, "hall-repair")
        cls.recorded = " ".join(re.search(r'<aside id="recorded".*?</aside>', page, re.S)[0].split())

    def setUp(self):
        self.source = json.loads(SOURCE.read_text(encoding="utf-8"))
        self.day = parse_day(self.source)

    def test_walkthrough_summary_matches_recorded_report_scores(self):
        extract = SOURCE.parents[1] / "evaluation/results/pump-reports-v1.json"
        slots = json.loads(extract.read_text(encoding="utf-8"))["slots"]
        count = len({row["report"] for row in slots})
        self.assertIn(f"On {count} simulated technician reports", self.recorded)
        for method, label in [("rules", "simple rules"), ("agent", "local AI agent")]:
            correct = sum(row["score"] for row in slots if row["method"] == method)
            self.assertIn(f"{label} gave {correct}", self.recorded)

    def test_all_rows_and_stops_match_the_team_day_forecast(self):
        self.assertEqual(self.data["now"], self.day.now)
        self.assertEqual(self.data["depot"], self.day.depot)
        for row, route in zip(self.data["routes"], forecast(self.day), strict=True):
            tech = route.technician
            self.assertEqual(row["tech"], tech.id)
            self.assertEqual(row["location"], tech.location)
            self.assertEqual(row["skills"], sorted(tech.skills))
            self.assertEqual(row["shift"], list(tech.shift))
            self.assertEqual((row["ready"], row["back"]), (route.ready, route.back))
            for stop, projected in zip(row["stops"], route.visits, strict=True):
                visit = projected.visit
                self.assertEqual((stop["id"], stop["site"]), (visit.id, visit.location))
                self.assertEqual(stop["skill"], visit.required_skill)
                self.assertEqual(stop["window"], list(visit.customer_window))
                self.assertEqual(stop["locked"], visit.locked)
                self.assertEqual(stop["active"], visit.start < self.day.now)
                self.assertEqual((stop["start"], stop["finish"]), (projected.start, projected.finish))

    def test_workload_excludes_elapsed_service_waiting_and_driving(self):
        first, second, third = self.data["routes"]
        self.assertEqual([r["service_left"] for r in (first, second, third)], [90, 60, 30])
        active, clinic, market = first["stops"]
        self.assertIsNone(active["arrive"])
        self.assertIsNone(active["depart"])
        self.assertEqual(clinic["depart"], active["finish"])
        self.assertEqual(clinic["arrive"] - clinic["depart"], 15)
        self.assertEqual(clinic["start"] - clinic["arrive"], 5)
        self.assertEqual(first["back"] - market["finish"], 15)
        self.assertEqual(second["stops"][0]["depart"], self.day.now)
        self.assertEqual(third["stops"][0]["depart"], third["shift"][0])

    def test_boundary_and_directed_travel_follow_the_input(self):
        self.source["now"] = "12:15"
        self.source["travel_minutes"]["Mill"]["Clinic"] = 20
        first = board.snapshot(parse_day(self.source))["routes"][0]
        mill, clinic, _ = first["stops"]
        self.assertFalse(mill["active"])
        self.assertEqual(first["service_left"], 115)
        self.assertEqual(clinic["arrive"], clinic["start"])

    def test_only_idle_technicians_can_be_absent_and_their_visits_remain_visible(self):
        self.assertEqual([row["tech"] for row in self.data["absences"]], [27, 38])
        for row in self.data["absences"]:
            routes = forecast(self.day, absent=row["tech"])
            route = next(r for r in routes if r.technician.id == row["tech"])
            for key in ("ready", "back", "overtime", "service_left"):
                self.assertIsNone(row[key])
            for stop, projected in zip(row["stops"], route.visits, strict=True):
                visit = projected.visit
                self.assertEqual(stop["id"], visit.id)
                self.assertEqual(stop["planned"], [visit.start, visit.finish])
                self.assertEqual(stop["missed_lock"], projected.missed_lock)
                self.assertEqual(stop["locked"], visit.locked)
                for key in ("start", "finish", "depart", "arrive", "past_window"):
                    self.assertIsNone(stop[key])

    def test_every_later_finish_matches_an_independent_call_to_forecast(self):
        active, = (v for v in self.day.visits if v.start < self.day.now)
        finishes = range(active.finish + 1, 24 * 60)
        for finish, row in zip(finishes, self.data["overruns"], strict=True):
            with self.subTest(finish=clock(finish)):
                routes = forecast(self.day, overrun=(active.id, clock(finish)))
                route = next(r for r in routes if r.technician.id == active.technician)
                self.assertEqual((row["tech"], row["ready"]), (active.technician, finish))
                self.assertEqual((row["back"], row["overtime"]), (route.back, route.overtime))
                self.assertEqual(row["service_left"], 90 + finish - active.finish)
                previous = None
                for stop, projected in zip(row["stops"], route.visits, strict=True):
                    visit = projected.visit
                    self.assertEqual(stop["id"], visit.id)
                    self.assertEqual(stop["planned"], [visit.start, visit.finish])
                    self.assertEqual((stop["start"], stop["finish"]), (projected.start, projected.finish))
                    self.assertEqual(stop["missed_lock"], projected.missed_lock)
                    self.assertEqual(stop["past_window"], projected.past_window)
                    if previous:
                        travel = self.day.travel_minutes[previous.visit.location][visit.location]
                        self.assertEqual(stop["depart"], previous.finish)
                        self.assertEqual(stop["arrive"], previous.finish + travel)
                    else:
                        self.assertIsNone(stop["depart"])
                        self.assertIsNone(stop["arrive"])
                    previous = projected

    def test_extra_minutes_cross_distinct_lock_window_and_return_boundaries(self):
        cases = self.data["overruns"]
        for extra, late, window, overtime in [
            (5, 0, 0, 0), (6, 1, 0, 0), (20, 15, 0, 0), (21, 16, 1, 0),
            (25, 20, 5, 0), (26, 21, 6, 1), (30, 25, 10, 5),
        ]:
            row = cases[extra - 1]
            mill, clinic, market = row["stops"]
            self.assertEqual(clinic["start"] - clinic["planned"][0], late)
            self.assertEqual(clinic["missed_lock"], late > 0)
            self.assertEqual(clinic["past_window"], window)
            self.assertEqual((mill["past_window"], market["past_window"]), (overtime, overtime))
            self.assertEqual(row["overtime"], overtime)

    def test_every_investigation_matches_regular_shift_recovery(self):
        for name, data in [("team-day", self.data), ("hall-repair", self.hall)]:
            day = parse_day(json.loads(SOURCE.with_name(name + ".json").read_text(encoding="utf-8")))
            active, = (v for v in day.visits if v.start < day.now)
            events = [dict(absent=t.id) for t in day.technicians if t.id != active.technician]
            events.extend(dict(overrun=(active.id, clock(t))) for t in range(active.finish + 1, 1440))
            for event, row in zip(events, data["absences"] + data["overruns"], strict=True):
                with self.subTest(example=name, **event):
                    result = recover(day, **event)
                    self.assertEqual(row["conflicts"], [asdict(c) for c in result.conflicts])
                    for shown, option in zip(row["options"], result.options, strict=True):
                        self.assertEqual(shown["drive"], option.plan.drive_minutes)
                        self.assertEqual(shown["shift"], option.plan.start_change_minutes)
                        self.assertEqual(shown["changes"], [asdict(c) for c in option.review.changes])
                        self.assertEqual([g["visit"] for g in shown["gaps"]], list(option.review.uncovered))
                        self.assert_preview(day, event, shown, option)

    def assert_preview(self, day, event, shown, option):
        assignments, uncovered = [], []
        driving = 0
        visits = {v.id: v for v in day.visits}
        for route in shown["routes"]:
            previous = route["ready"]
            if route["tech"] == event.get("absent"):
                self.assertIsNone(previous)
                self.assertIsNone(route["back"])
            for stop in route["stops"]:
                visit = visits[stop["id"]]
                self.assertEqual(stop["planned"], [visit.start, visit.finish])
                self.assertFalse(stop["missed_lock"])
                self.assertFalse(stop["past_window"])
                if stop["start"] is None:
                    self.assertFalse(visit.locked)
                    uncovered.append(visit.id)
                    continue
                assignments.append(dict(visit=visit.id, technician=route["tech"], start=clock(stop["start"])))
                if stop["active"]:
                    self.assertEqual(stop["finish"], previous)
                    if "overrun" in event:
                        self.assertEqual(clock(stop["finish"]), event["overrun"][1])
                else:
                    self.assertEqual(stop["finish"] - stop["start"], visit.duration_minutes)
                    self.assertEqual(stop["depart"], previous)
                    self.assertLessEqual(stop["arrive"], stop["start"])
                    driving += stop["arrive"] - previous
                previous = stop["finish"]
            if route["back"] is not None:
                driving += route["back"] - previous
        self.assertEqual(driving, shown["drive"])
        proposal = {"assignments": assignments, "uncovered": uncovered}
        self.assertEqual(proposal, option.proposal())
        review = check(day, proposal, **event)
        self.assertEqual(review, option.review)
        self.assertFalse(review.issues)
        self.assertEqual({r["tech"]: r["back"] for r in shown["routes"] if r["back"] is not None},
                         {r.technician: r.back for r in review.returns})

    def test_uncovered_market_has_a_reason_for_each_technician(self):
        gap, = self.data["absences"][1]["options"][0]["gaps"]
        self.assertEqual((gap["visit"], gap["minutes"]), ("V301", 30))
        self.assertEqual(gap["reasons"], [
            "Tech 14 · Locked at Clinic 13:15–13:45", "Tech 27 · Missing motor skill", "Tech 38 · Absent",
        ])

    def test_build_only_and_default_launch_are_self_contained(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(board.webbrowser, "open") as launch:
            root = Path(folder)
            (root / "cases").mkdir()
            hall = SOURCE.with_name("hall-repair.json")
            (root / "cases/hall-repair.json").write_bytes(hall.read_bytes())
            self.source["technicians"][0]["skills"].append("</script><b>test</b>")
            (root / "cases/team-day.json").write_text(json.dumps(self.source), encoding="utf-8")
            with patch.object(board, "ROOT", root), patch("builtins.print"):
                with patch("sys.argv", ["planner.board", "--no-open"]):
                    board.main()
                launch.assert_not_called()
                path = root / "dist/board.html"
                page = path.read_text(encoding="utf-8")
                self.assertIn("</script><b>test</b>", embedded(page)["routes"][0]["skills"])
                self.assertNotRegex(page, r"</script><b>|<script[^>]+src=|<link|/\* (styles|script) \*/")
                with patch("sys.argv", ["planner.board"]):
                    board.main()
                launch.assert_called_once_with(path.as_uri())
                self.assertEqual(page, path.read_text(encoding="utf-8"))
