import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation import rules
from evaluation.__main__ import ROOT, SOURCES, check, slots, verify_file
from evaluation.protocol import Briefing, decode


def visit():
    # Separate practice roster and messages for tool, rules and grader tests.
    tech = {
        "id": 7, "skills": ["lift"], "shift": ["08:00", "15:00"],
        "availability": [["09:00", "09:30"], ["10:00", "10:40"]],
        "outbound_minutes": 5, "return_minutes": 5,
    }
    return {
        "earliest_departure": "09:00", "required_skill": "lift",
        "duration_minutes": 20, "customer_window": ["09:00", "11:00"],
        "technicians": [tech, dict(tech, id=8, skills=["other"])],
    }


class PreparationTests(unittest.TestCase):
    def test_check_does_not_run_or_grade_either_method(self):
        with patch.object(rules, "interpret") as baseline, patch.object(Briefing, "grade") as grade:
            condition = check()
        baseline.assert_not_called()
        grade.assert_not_called()
        order = list(slots(condition))
        self.assertEqual(len(order), 24)
        self.assertEqual(len(set(order)), 24)
        self.assertEqual(order[:4], [("R01", "rules"), ("R01", "agent"),
                                     ("R02", "agent"), ("R02", "rules")])
        self.assertEqual(condition["limits"]["attempts_per_slot"], 1)
        self.assertEqual(condition["limits"]["external_requests"], 0)
        self.assertEqual([t["function"]["name"] for t in condition["tools"]], ["inspect", "preview"])

    def test_changed_input_or_runtime_fails_before_trials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (*SOURCES, "evaluation/v1.sha256"):
                (root / name).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(ROOT / name, root / name)
            check(root)
            path = root / "evaluation/reports.json"
            original = hashlib.sha256(path.read_bytes()).hexdigest()
            verify_file(path, original)
            path.write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError, "frozen"):
                check(root)
            with self.assertRaisesRegex(ValueError, "differs"):
                verify_file(path, original)


class BriefingTests(unittest.TestCase):
    def setUp(self):
        self.briefing = Briefing(visit())

    def test_inputs_require_complete_facts_and_keep_the_key_out(self):
        incomplete = visit()
        del incomplete["technicians"][1]["return_minutes"]
        with self.assertRaisesRegex(ValueError, "return_minutes"):
            Briefing(incomplete)
        facts = self.briefing.inputs(["Waiting for a part."])
        self.assertEqual(set(facts), {"now", "visit", "options", "report"})
        self.assertEqual(facts["report"], [{"line": 1, "text": "Waiting for a part."}])
        self.assertEqual(len(facts["options"]), 2)
        facts["visit"]["technicians"].clear()
        self.assertEqual(self.briefing.inputs(["Update"])["visit"], visit())

    def test_inspection_and_what_if_changes_never_edit_the_roster(self):
        tool = self.briefing.tool
        change = {"action": "delay", "technician": 7, "until": "09:40"}
        after = tool("preview", change)
        self.assertEqual([o["depart"] for o in after["options"]], ["10:00"])
        absent = tool("preview", dict(change, action="absent", until=None))
        self.assertFalse(absent["options"])
        inspected = tool("inspect", {"technician": 7})
        self.assertEqual(len(inspected["options"]), 2)
        inspected["technician"]["availability"].clear()
        self.assertEqual(after, tool("preview", change))
        self.assertIn("missing skill", tool("inspect", {"technician": 8})["conflicts"][0])

    def test_reject_writes_unrecognized_ids_and_invalid_arguments(self):
        change = {"action": "delay", "technician": 7, "until": "09:40"}
        for name, args in [
            ("assign", {"technician": 7}), ("inspect", {"technician": 99}),
            ("inspect", {"technician": 7.0}), ("preview", dict(change, approve=True)),
            ("preview", dict(change, until="09:60")), ("preview", dict(change, until="08:59")),
            ("preview", dict(change, action="absent")), ("preview", dict(change, action="overtime")),
        ]:
            with self.subTest(name=name, args=args), self.assertRaises(ValueError):
                self.briefing.tool(name, args)

    def test_rules_on_practice_lines(self):
        def read(*lines):
            return rules.interpret(self.briefing.inputs(list(lines)))

        self.assertEqual(read("Technician 7 is unavailable today.")["action"], "absent")
        prediction = read("The part is here.", "Tech 7 is free at 10:08.")
        self.assertEqual(prediction, {"action": "delay", "technician": 7,
                                      "until": "10:08", "reason": None, "evidence": [2]})
        self.assertEqual(read("Tech 8 may leave early.")["reason"], "uncertain")
        self.assertEqual(read("Tech 92 is out today.")["reason"], "unknown_id")
        self.assertEqual(read("Who is on call?")["reason"], "missing_id")
        self.assertEqual(read("Tech 7 is out today.", "Tech 7 is free at 09:00.")["reason"], "conflict")

    def test_grading_distinguishes_evidence_referrals_and_matching_previews(self):
        change = {"action": "delay", "technician": 7, "until": "10:10"}
        delay = dict(change, reason=None, evidence=[2])
        refer = {"action": "refer", "technician": None, "until": None,
                 "reason": "uncertain", "evidence": [1, 2]}
        grade = self.briefing.grade
        for key, prediction, outcome in [
            (delay, delay, "correct"), (delay, refer, "unnecessary_referral"),
            (refer, delay, "missed_referral"), (refer, dict(refer, evidence=[2, 1]), "correct"),
            (refer, dict(refer, reason="conflict"), "wrong_reason"),
            (delay, dict(delay, until="10:11"), "wrong_change"),
            (delay, dict(delay, evidence=[1]), "wrong_evidence"),
        ]:
            self.assertEqual(grade(key, prediction, 2, method="rules"), outcome)
        for refs in ([], [0], [1, 1], [True], [3], "2"):
            self.assertEqual(grade(delay, dict(delay, evidence=refs), 2, method="rules"), "invalid")
        other = dict(change, until="10:11")
        self.assertEqual(grade(delay, delay, 2, method="agent", previews=[other]), "missing_preview")
        self.assertEqual(grade(delay, delay, 2, method="agent", previews=[change]), "correct")
        self.assertEqual(grade(refer, refer, 2, method="agent"), "correct")

    def test_ambiguous_or_malformed_json_is_rejected(self):
        for raw in ('{"until":null,"until":"10:05"}', '{"x":NaN}', "ok {}", "{} {}"):
            with self.assertRaises(ValueError):
                decode(raw)
