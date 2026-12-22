import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import verify_case as case
from scripts import verify_source as source


class DispatchCaseTests(unittest.TestCase):
    def setUp(self):
        self.data = case.load_evidence()

    def test_return_trips_change_the_decision(self):
        visits = case.compare(self.data, "12:40")
        self.assertEqual(
            [(v.technician, case.clock(v.start), case.clock(v.finish), case.clock(v.back),
              v.customer_late, v.overtime, v.fits) for v in visits],
            [(593, "13:19", "14:50", "15:29", 0, 0, True),
             (68, "13:21", "14:52", "15:33", 0, 3, False),
             (558, "13:53", "15:24", "16:37", 0, 67, False)],
        )

    def test_every_departure_in_the_shift(self):
        # Latest departures calculated backwards from 15:30, inclusive.
        cutoffs = {558: "11:33", 68: "12:37", 593: "12:41"}
        for minute in range(450, 931):
            time = f"{minute // 60:02d}:{minute % 60:02d}"
            expected = {n for n, last in cutoffs.items() if time <= last}
            actual = {v.technician for v in case.compare(self.data, time) if v.fits}
            self.assertEqual(actual, expected, time)

    def test_customer_window_is_independent_of_shift(self):
        self.data["customer_window"][1] = "14:49"
        first = case.compare(self.data, "12:40")[0]
        self.assertEqual((first.customer_late, first.overtime), (1, 0))
        self.assertFalse(first.fits)

    def test_wait_for_customer_and_use_separate_return_time(self):
        self.data["customer_window"][0] = "13:20"
        self.data["qualified_regulars"][-1]["return_minutes"] = 40
        first = case.compare(self.data, "12:40")[0]
        self.assertEqual(case.clock(first.start), "13:20")
        self.assertEqual(case.clock(first.back), "15:31")
        self.assertFalse(first.fits)

    def test_bad_departure(self):
        for time in ("7:30", "12:60", "24:00", "07:29", "15:31"):
            with self.subTest(time=time), self.assertRaises(ValueError):
                case.compare(self.data, time)

    def test_command_reports_no_options_after_cutoff(self):
        result = subprocess.run(
            [sys.executable, case.__file__, "--depart", "12:42"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("Within both limits: none", result.stdout)
        self.assertIn("No assignment made", result.stdout)


class SourceTests(unittest.TestCase):
    # Small synthetic data keeps the source check testable offline.
    sample = b"""Technician id 1, skills ["X"], time window [2020-02-26T08:00:00, 2020-02-26T17:00:00], investment option false
Technician id 2, skills ["XY"], investment option false
Technician id 3, skills ["X"], investment option true
Task id 1181, skills ["X"], duration 20, time window [2020-02-26T09:00:00, 2020-02-26T15:00:00], relevant technician ids [1, 2, 3]
Travel time:
task1181technician10: 95.0
task1181technician1: 12.0
technician1task1181: 8.0
"""

    def test_qualified_roster_and_directed_edges(self):
        row = source.extract(io.BytesIO(self.sample))
        self.assertEqual((row["listed_count"], row["regular_count"]), (3, 2))
        self.assertEqual(row["qualified_regulars"], [
            {"id": 1, "shift": ["08:00", "17:00"], "outbound_minutes": 8, "return_minutes": 12}
        ])

    def test_missing_leg_is_never_guessed(self):
        incomplete = self.sample.replace(b"task1181technician1: 12.0\n", b"")
        with self.assertRaisesRegex(ValueError, "Missing travel times"):
            source.extract(io.BytesIO(incomplete))

    def test_changed_inputs_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            altered = Path(folder) / "changed"
            altered.write_bytes(case.EVIDENCE.read_bytes().replace(b"91", b"90"))
            with self.assertRaisesRegex(ValueError, "differs"):
                case.load_evidence(altered)
            with self.assertRaisesRegex(ValueError, "original"):
                source.verify(altered)
