"""Audit the recorded disruptions-v1 attempts without executing either scheduler or the reader."""

import unittest
from collections import Counter

from evaluation.disruption_grading import summary
from evaluation.disruptions import FOLDER, MATERIAL, ROOT, check, fingerprint, slots
from evaluation.protocol import decode


def read(name):
    return decode((ROOT / name).read_text(encoding="utf-8"))


class DisruptionResultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.condition = check()  # Includes independent timetable enumeration.
        cls.record = read("evaluation/results/disruptions-v1.json")
        cls.rows = cls.record["slots"]
        cls.answers = read(f"{FOLDER}/answers.json")
        schedules = read(f"{FOLDER}/schedules.json")
        cls.days = {e["id"]: schedules["days"][e["day"]] for e in schedules["incidents"]}
        cls.totals = summary(cls.record)

    def test_published_run_matches_the_protocol_and_all_reservations(self):
        record = self.record
        self.assertEqual(record["mode"], "measure")
        self.assertEqual(record["condition"], self.condition["id"])
        self.assertEqual(record["material_sha256"], fingerprint(ROOT, MATERIAL))
        self.assertEqual(record["method_sha256"], self.condition["method_sha256"])
        self.assertEqual(record["target_revision"], self.condition["method_revision"])
        self.assertEqual(record["revision"], "b08206f3bf526f2e6895731e617be546a363b81d")
        self.assertEqual(record["runner_sha256"], "8d1fe419c08538b110c820502be7fd2a5b78f2aa0c13748e5473e2648eb47ea7")
        self.assertEqual(record["limits"], self.condition["limits"])
        self.assertIsNone(record["stop"])
        self.assertEqual([(r["case"], r["method"]) for r in self.rows], list(slots(self.condition)))
        self.assertEqual(len(self.rows), 30)
        for row in self.rows:
            self.assertEqual(set(row), {"case", "method", "status", "elapsed_ms", "observed", "grade"})
            self.assertEqual(row["status"], "completed")
            self.assertTrue(0 < row["elapsed_ms"] < 1000 * self.condition["limits"]["seconds_per_slot"])

    def test_all_stops_gaps_fixed_conflicts_and_conditional_minutes(self):
        for row in self.rows:
            if row["method"] == "rules":
                continue
            name, method = row["case"], row["method"]
            with self.subTest(case=name, method=method):
                key = self.answers["schedules"][name]
                result = row["observed"]
                self.assertEqual(set(result), {"regular", "requests", "conflicts"})
                self.assertCountEqual(result["conflicts"], key["conflicts"])
                if method == "retain":
                    # Reconstruct the expected unchanged bookings from the original day.
                    gaps = key["retain_gaps"]
                    regular = []
                    if gaps is not None:
                        stops = [[v["technician"], v["id"], v["start"]]
                                 for v in self.days[name]["visits"] if v["id"] not in gaps]
                        stops.sort(key=lambda stop: (stop[0], stop[2]))
                        regular.append({"stops": stops, "uncovered": gaps})
                    self.assertEqual(result["requests"], [])
                else:
                    regular = key["regular"]
                    self.assertEqual(result["requests"], key["requests"])
                self.assertEqual(result["regular"], regular)
                state, kept, avoidable = "blocked", None, None
                if regular:
                    state = "partial" if regular[0]["uncovered"] else "complete"
                    kept = [v for _, v, _ in regular[0]["stops"]]
                    avoidable = len(key["regular"][0]["stops"]) - len(kept)
                self.assertEqual(row["grade"], {"state": state, "kept": kept, "avoidable_gaps": avoidable,
                                                "flags": [], "score": 1})

    def test_coverage_counts_only_the_first_regular_choice_on_both_sides(self):
        self.assertEqual(self.totals["retain"]["states"], {"partial": 6, "blocked": 4})
        self.assertEqual(self.totals["recover"]["states"], {"complete": 3, "partial": 3, "blocked": 4})
        for method in ("retain", "recover"):
            self.assertEqual(self.totals[method]["correct"], 10)
        coverage = self.totals["coverage"]
        self.assertEqual(coverage["excluded"], ["S02", "S05", "S09", "S10"])
        self.assertEqual(sum(len(self.days[name]["visits"]) for name in coverage["paired"]), 19)
        self.assertEqual((coverage["retained"], coverage["recovered"]), (10, 14))
        self.assertEqual({name: pair["recover"] - pair["retain"] for name, pair in coverage["paired"].items()},
                         {"S01": 1, "S03": 1, "S04": 1, "S06": 0, "S07": 0, "S08": 1})
        self.assertTrue(coverage["improved"])

    def test_report_decisions_evidence_and_overlapping_errors(self):
        expected = self.answers["reports"]
        self.assertEqual(sum(a["action"] == "refer" for a in expected.values()), 4)
        errors = {
            "T04": ["unnecessary_referral"],
            "T06": ["wrong_change", "wrong_evidence"],
            "T10": ["unnecessary_referral", "wrong_evidence"],
        }
        for row in self.rows:
            if row["method"] != "rules":
                continue
            name, actual = row["case"], row["observed"]
            with self.subTest(case=name):
                answer = expected[name]
                flags = errors.get(name, [])
                self.assertEqual(row["grade"], {"score": int(not flags), "flags": flags,
                                                "review": actual["action"] == "refer"})
                self.assertEqual(set(actual["evidence"]) != set(answer["evidence"]), "wrong_evidence" in flags)
                if name == "T06":
                    self.assertEqual((answer["action"], answer["technician"], answer["until"]), ("delay", 144, "11:28"))
                    self.assertEqual(actual, {"action": "absent", "technician": 144, "until": None,
                                              "reason": None, "evidence": [1]})
                elif name in ("T04", "T10"):
                    self.assertEqual(answer["action"], "absent")
                    self.assertEqual(actual, {"action": "refer", "technician": None, "until": None,
                                              "reason": "unclear", "evidence": [1, 2]})
                else:
                    self.assertEqual(actual, answer)
        rules = self.totals["rules"]
        self.assertEqual(rules["flags"], Counter(f for flags in errors.values() for f in flags))
        self.assertEqual((rules["correct"], rules["slots"]), (7, 10))
        self.assertEqual((rules["correct_referrals"], rules["manual_review"]), (4, 6))
        self.assertEqual((rules["automatic_correct"], rules["automatic_proposals"]), (3, 4))
        self.assertFalse(rules["fewer_reviews_without_errors"])
