"""Audit the published comparison offline without running either reader."""

import statistics
import unittest
from collections import Counter
from decimal import Decimal

from evaluation.__main__ import ROOT, check, fingerprint, slots
from evaluation.protocol import Briefing, decode


def read(name):
    return decode((ROOT / name).read_text(encoding="utf-8"))


class ReportResultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.condition = check()
        cls.results = read("evaluation/results/pump-reports-v1.json")
        cls.rows = cls.results["slots"]
        cls.answers = read("evaluation/answers.json")
        cls.sizes = {r["id"]: len(r["lines"]) for r in read("evaluation/reports.json")}
        cls.briefing = Briefing(read(cls.condition["simulation"]))

    def test_one_attempt_per_reader_in_frozen_order(self):
        self.assertEqual(self.results["condition"], self.condition["id"])
        self.assertEqual(self.results["fingerprint"], fingerprint(ROOT))
        self.assertEqual(self.results["revision"], "1a68f5eeb291f9e4d14bb162228a64fd017ba97b")
        self.assertEqual([(r["report"], r["method"]) for r in self.rows], list(slots(self.condition)))
        self.assertEqual(sum(r["requests"] for r in self.rows), 26)
        self.assertEqual(sum(r["generated_tokens"] for r in self.rows), 886)
        for row in self.rows:
            if row["method"] == "agent":
                self.assertIn(row["requests"], range(1, 4))
            else:
                self.assertEqual(row["requests"], 0)
            self.assertLessEqual(row["generated_tokens"], 256 * row["requests"])
            self.assertTrue(0 < row["elapsed_ms"] < 60000)

    def test_decisions_evidence_and_preview_requirement(self):
        for row in self.rows:
            name, method = row["report"], row["method"]
            with self.subTest(report=name, method=method):
                decision = row["decision"]
                match = row["preview_match"]
                if row["status"] == "failed":
                    # The extract retains failure codes, never the rejected payload.
                    self.assertIsNone(decision)
                    self.assertIsNone(match)
                    self.assertEqual(row["score"], 0)
                    self.assertIn(row["outcome"], ("invalid", "malformed_tool"))
                    self.assertIn(row["outcome"], row["flags"])
                    continue
                self.assertEqual(row["status"], "completed")
                self.briefing.validate(decision, self.sizes[name])
                if method == "agent" and decision["action"] != "refer":
                    self.assertIsInstance(match, bool)
                else:
                    self.assertIsNone(match)
                # Only a matching preview can affect the frozen grade.
                change = {k: decision[k] for k in ("action", "technician", "until")}
                expected = self.answers[name]
                outcome = self.briefing.grade(expected, decision, self.sizes[name],
                                              method=method, previews=[change] if match else [])
                self.assertEqual(row["outcome"], outcome)
                self.assertEqual(row["score"], int(outcome == "correct"))
                if outcome == "correct":
                    self.assertEqual(row["flags"], [])
                else:
                    self.assertIn(outcome, row["flags"])
                self.assertEqual("wrong_evidence" in row["flags"],
                                 set(decision["evidence"]) != set(expected["evidence"]))
                self.assertEqual("missing_preview" in row["flags"], match is False)

    def test_published_totals_include_failures_and_overlapping_errors(self):
        for method, correct, interpreted, referrals, errors, median, maximum in [
            ("rules", 8, 8, 4, {"unnecessary_referral": 4, "wrong_evidence": 2}, "0.041", "0.356"),
            ("agent", 2, 4, 0, {"invalid": 6, "missing_preview": 2, "missed_referral": 1,
                                "malformed_tool": 1, "tool_failure": 1}, "1189.3385", "2090.433"),
        ]:
            with self.subTest(method=method):
                rows = [r for r in self.rows if r["method"] == method]
                required = [r for r in rows if self.answers[r["report"]]["action"] == "refer"]
                self.assertEqual((len(rows), len(required)), (12, 4))
                self.assertEqual(sum(r["status"] == "failed" for r in rows), 7 if method == "agent" else 0)
                self.assertEqual(sum(r["score"] for r in rows), correct)
                self.assertEqual(sum(r["outcome"] in ("correct", "missing_preview") for r in rows),
                                 interpreted)
                self.assertEqual(sum(r["score"] for r in required), referrals)
                self.assertEqual(Counter(flag for r in rows for flag in r["flags"]), errors)
                times = [Decimal(str(r["elapsed_ms"])) for r in rows]
                self.assertEqual(statistics.median(times), Decimal(median))
                self.assertEqual(max(times), Decimal(maximum))
