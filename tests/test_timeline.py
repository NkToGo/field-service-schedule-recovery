import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planner import clock, plan, timeline
from scripts import verify_case


def embedded_cases(page):
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page)[1])


class TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pump, cls.reference = embedded_cases(timeline.render())

    def test_every_minute_in_both_simulations_matches_the_planner(self):
        for case, (name, data) in zip((self.pump, self.reference), timeline.simulations()):
            self.assertEqual(case["name"], name)
            self.assertEqual(len(case["frames"]), 31)
            for time, frame in enumerate(case["frames"], 760):
                result = plan(data, earliest=clock(time))
                rows = frame["rows"]
                self.assertEqual(frame["time"], time)
                self.assertEqual(case["nearest"], result.nearest_qualified.id)
                self.assertEqual(frame["count"], len(result.options))
                self.assertEqual({int(k) for k, r in rows.items() if r["latest"] is None},
                                 set(result.excluded))
                for trip in result.options:
                    row = rows[str(trip.technician)]
                    self.assertEqual(row["verdict"], "Fits")
                    self.assertEqual(row["latest"], trip.latest_departure)
                    for field in ("depart", "arrive", "start", "finish", "back"):
                        self.assertEqual(row["trip"][field], getattr(trip, field))

    def test_reference_includes_rejected_trips_at_their_actual_times(self):
        self.assertEqual(timeline.EVIDENCE_SHA256, verify_case.EVIDENCE_SHA256)
        case = verify_case.load_evidence()
        for frame in self.reference["frames"]:
            for visit in verify_case.compare(case, clock(frame["time"])):
                row = frame["rows"][str(visit.technician)]
                trip = row["trip"]
                self.assertEqual((trip["start"], trip["finish"], trip["back"], trip["overtime"]),
                                 (visit.start, visit.finish, visit.back, visit.overtime))
                self.assertEqual(row["latest"] is not None, visit.fits)

    def test_wait_overtime_and_no_invented_trips(self):
        rows = self.pump["frames"][0]["rows"]
        self.assertEqual(self.pump["nearest"], 21)
        trip = rows["21"]["trip"]
        self.assertEqual(trip["start"] - trip["arrive"], 15)
        self.assertEqual(rows["21"]["verdict"], "10 min overtime")
        self.assertEqual(rows["34"]["latest"], 765)
        self.assertEqual(rows["57"]["trip"]["depart"], 770)
        self.assertEqual(rows["62"]["verdict"], "Skill missing")
        self.assertEqual(rows["85"]["verdict"], "Unavailable")
        for key in ("62", "85"):
            self.assertTrue(all(f["rows"][key]["trip"] is None for f in self.pump["frames"]))

    def test_last_departure_then_no_fit(self):
        for case, tech, cutoff, miss in [
            (self.pump, "57", 775, "1 min late"),
            (self.reference, "593", 761, "1 min overtime"),
        ]:
            self.assertEqual(case["last"], cutoff)
            offset = cutoff - case["frames"][0]["time"]
            last, after = case["frames"][offset:offset + 2]
            self.assertEqual((last["count"], after["count"]), (1, 0))
            self.assertEqual(last["rows"][tech]["latest"], cutoff)
            self.assertIn(clock(cutoff), last["rows"][tech]["note"])
            self.assertEqual(after["rows"][tech]["verdict"], miss)

    def test_build_only_and_default_launch_use_a_self_contained_page(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(timeline.webbrowser, "open") as launch:
            cases = timeline.simulations()
            cases[0][1]["technicians"][0]["skills"].append("</script><b>test</b>")
            with (patch.object(timeline, "ROOT", Path(folder)),
                  patch.object(timeline, "simulations", return_value=cases),
                  patch("builtins.print")):
                with patch("sys.argv", ["planner.timeline", "--no-open"]):
                    timeline.main()
                launch.assert_not_called()
                path = Path(folder) / "dist/timeline.html"
                page = path.read_text(encoding="utf-8")
                self.assertNotIn("</script><b>", page)
                self.assertIn("</script><b>test</b>", embedded_cases(page)[0]["staff"][0]["skills"])
                self.assertNotRegex(page, r"<script[^>]+src=|<link|/\* (styles|script) \*/")
                with patch("sys.argv", ["planner.timeline"]):
                    timeline.main()
                launch.assert_called_once_with(path.as_uri())
