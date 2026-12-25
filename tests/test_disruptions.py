"""Check preparation and isolation without measuring any disruption case."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from evaluation.disruptions import FOLDER, MATERIAL, METHODS, ROOT, check, fingerprint, slots


class DisruptionProtocolTests(unittest.TestCase):
    def test_reserved_attempts_and_limits(self):
        condition = check()
        order = list(slots(condition))
        self.assertEqual(len(order), 30)
        self.assertEqual(len(set(order)), 30)
        self.assertEqual(order[:4], [("S01", "retain"), ("S01", "recover"),
                                     ("S02", "recover"), ("S02", "retain")])
        self.assertEqual(order[20:], [(f"T{n:02}", "rules") for n in range(1, 11)])
        self.assertEqual(Counter(method for _, method in order), {"retain": 10, "recover": 10, "rules": 10})
        self.assertEqual(condition["limits"], {
            "attempts_per_slot": 1, "seconds_per_slot": 10, "seconds_total": 300,
            "model_requests": 0, "external_requests": 0,
        })

    def test_check_runs_without_importing_the_planner_reader_or_grader(self):
        script = """
import runpy, sys
for name in ("planner", "evaluation.rules", "evaluation.protocol", "evaluation.runner"):
    sys.modules[name] = None
runpy.run_module("evaluation.disruptions", run_name="__main__")
"""
        result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("10 incidents | 10 reports | 30 planned attempts", result.stdout)
        self.assertIn("No trials run. No scores recorded.", result.stdout)

    def test_inputs_stay_separate_from_previous_examples(self):
        def read(name):
            return json.loads((ROOT / name).read_text(encoding="utf-8"))

        schedules = read(f"{FOLDER}/schedules.json")
        messages = read(f"{FOLDER}/reports.json")
        previous = [read(f"cases/{case}.json") for case in ("team-day", "hall-repair", "late-repairs")]
        for day in schedules["days"].values():
            self.assertNotIn(day, previous)
        self.assertNotEqual(messages["visit"], read("cases/pump-repair.json"))
        prior = [row["lines"] for row in read("evaluation/reports.json")]
        for report in messages["reports"]:
            self.assertNotIn(report["lines"], prior)
        self.assertEqual(sum("absent" in row for row in schedules["incidents"]), 5)
        key = read(f"{FOLDER}/answers.json")
        self.assertEqual(Counter(a["action"] for a in key["reports"].values()),
                         {"refer": 4, "absent": 3, "delay": 3})

    def copy_material(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in (*MATERIAL, *METHODS, f"{FOLDER}/inputs.sha256"):
            (root / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, root / name)
        return root

    def test_material_and_method_drift_are_distinct(self):
        root = self.copy_material()
        for name in MATERIAL:
            with self.subTest(path=name):
                path = root / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "frozen"):
                    check(root)
                path.write_bytes(original)
        (root / "planner/day/recovery.py").write_text("", encoding="utf-8")
        check(root)
        with self.assertRaisesRegex(ValueError, "Method sources"):
            check(root, check_methods=True)

    def test_answer_checks_are_independent_of_the_digest(self):
        root = self.copy_material()
        answers = root / FOLDER / "answers.json"
        original = answers.read_text(encoding="utf-8")
        for group, name, field, wrong in [
            ("schedules", "S03", "regular", []),
            ("schedules", "S05", "conflicts", []),
            ("schedules", "S06", "requests", []),
            ("schedules", "S08", "retain_gaps", ["F3"]),
            ("reports", "T02", "technician", 999),
            ("reports", "T03", "reason", None),
            ("reports", "T06", "evidence", [3]),
        ]:
            with self.subTest(case=name):
                data = json.loads(original)
                data[group][name][field] = wrong
                answers.write_text(json.dumps(data), encoding="utf-8")
                (root / FOLDER / "inputs.sha256").write_text(fingerprint(root, MATERIAL), encoding="ascii")
                with self.assertRaisesRegex(ValueError, name):
                    check(root)
