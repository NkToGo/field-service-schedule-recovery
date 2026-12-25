import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planner import board
from planner.day import forecast, parse_day

SOURCE = Path(__file__).resolve().parents[1] / "cases/team-day.json"


def embedded(page):
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page)[1])


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.source = json.loads(SOURCE.read_text(encoding="utf-8"))
        self.day = parse_day(self.source)
        self.data = embedded(board.render())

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

    def test_build_only_and_default_launch_are_self_contained(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(board.webbrowser, "open") as launch:
            root = Path(folder)
            (root / "cases").mkdir()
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
