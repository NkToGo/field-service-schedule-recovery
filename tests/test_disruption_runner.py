"""Exercise execution and grading exclusively on the separate kiosk and gate examples."""

import io
import json
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from evaluation import disruption_runner as runner
from evaluation import disruption_worker as worker
from evaluation.disruption_grading import grade, summary
from evaluation.disruptions import slots
from evaluation.protocol import Briefing


class MethodTests(unittest.TestCase):
    def setUp(self):
        _, self.data = runner.prepare("practice")
        self.inputs = runner._inputs(self.data, "cover", "recover")
        self.answer = self.data["answers"]["schedules"]["cover"]

    def test_retain_checks_all_subsets_and_never_uses_a_limit(self):
        with patch.object(worker, "check", wraps=worker.check) as checks:
            result = worker.observe("retain", self.inputs)
        self.assertEqual(checks.call_count, 4)
        for call in checks.call_args_list:
            self.assertEqual(call.kwargs, {"absent": 4})
            self.assertTrue(set(call.args[1]["uncovered"]) <= {"Fan", "Panel"})
        self.assertEqual(result["regular"][0]["uncovered"], ["Fan", "Panel"])
        self.assertEqual(result["requests"], [])
        self.assertEqual(grade("retain", self.inputs, self.answer, result)["avoidable_gaps"], 1)

    def test_recovery_uses_one_call_and_no_labels(self):
        with patch.object(worker, "recover", wraps=worker.recover) as recover:
            observed = worker.observe("recover", self.inputs)
        recover.assert_called_once()
        self.assertEqual(recover.call_args.kwargs, {"absent": 4, "consider_overtime": {8: 5}})
        self.assertEqual(set(self.inputs), {"day", "absent", "consider_overtime"})
        self.assertEqual(grade("recover", self.inputs, self.answer, observed)["score"], 1)
        self.assertEqual(observed["requests"][0]["minutes"], {"8": 4})
        self.assertEqual(grade("retain", self.inputs, self.answer, observed)["state"], "invalid")

    def test_complete_plan_and_ordered_alternatives(self):
        inputs = runner._inputs(self.data, "late", "recover")
        inputs["overrun"][1] = "09:20"
        observed = worker.observe("recover", inputs)
        first = [[4, "Fan", "09:10"], [4, "Panel", "09:33"], [8, "Fuse", "08:50"], [12, "Test", "09:50"]]
        second = [first[0], first[2], [12, "Panel", "09:33"], first[3]]
        answer = {"regular": [{"stops": stops, "uncovered": []} for stops in (first, second)],
                  "conflicts": [], "requests": [], "retain_gaps": []}
        result = grade("recover", inputs, answer, observed)
        self.assertEqual((result["state"], result["score"]), ("complete", 1))
        observed["regular"].reverse()
        self.assertEqual(grade("recover", inputs, answer, observed)["flags"], ["wrong_regular"])

    def test_invalid_or_wrong_option_loses_the_entire_case(self):
        observed = worker.observe("recover", self.inputs)
        row = observed["regular"][0]
        request = observed["requests"][0]
        for group, bad in [
            ("regular", dict(row, stops=row["stops"][:-1])),
            ("regular", dict(row, uncovered=[])),
            ("regular", dict(row, authorized={"8": 1})),
            ("regular", dict(request, minutes={})),
            ("requests", dict(request, minutes={"8": 3})),
            ("requests", dict(request, minutes={"8": 5})),
            ("requests", dict(request, authorized={"8": 4})),
            ("requests", dict(request, stops=request["stops"] * 2)),
        ]:
            with self.subTest(group=group, bad=bad):
                changed = deepcopy(observed)
                changed[group].append(bad)
                result = grade("recover", self.inputs, self.answer, changed)
                self.assertEqual(result["score"], 0)
                self.assertIn(f"invalid_{group}_2", result["flags"])
        lower = dict(self.inputs, consider_overtime={"8": 3})
        self.assertIn("invalid_requests_1", grade("recover", lower, self.answer, observed)["flags"])
        self.assertEqual(grade("recover", self.inputs, self.answer, dict(observed, requests=[]))["flags"],
                         ["wrong_requests"])

    def test_all_issues_must_match_in_any_order_with_multiplicity(self):
        inputs = runner._inputs(self.data, "late", "recover")
        self.assertEqual(inputs["overrun"], ["Fuse", "09:23"])
        observed = worker.observe("recover", inputs)
        key = self.data["answers"]["schedules"]["late"]
        self.assertEqual(grade("recover", inputs, key, observed)["score"], 1)
        self.assertIsNone(grade("recover", inputs, key, observed)["kept"])
        issues = [[8, None, "overtime"], [8, "Fuse", "window"]]
        key = dict(key, conflicts=issues)
        self.assertEqual(grade("recover", inputs, key, dict(observed, conflicts=issues[::-1]))["score"], 1)
        changed = dict(observed, conflicts=[issues[0], issues[0]])
        result = grade("recover", inputs, key, changed)
        self.assertEqual(result["missed_conflicts"], [issues[1]])
        self.assertEqual(result["extra_conflicts"], [issues[0]])
        self.assertEqual(result["score"], 0)

    def test_fresh_briefing_with_no_answers_and_overlapping_errors(self):
        inputs = runner._inputs(self.data, "parts", "rules")
        expected = self.data["answers"]["reports"]["parts"]
        with patch.object(worker.rules, "interpret", wraps=worker.rules.interpret) as read:
            observed = worker.observe("rules", inputs)
        read.assert_called_once_with(Briefing(inputs["visit"]).inputs(inputs["lines"]))
        for prediction, flags in [
            (observed, ["unnecessary_referral", "wrong_evidence"]),
            (dict(expected, technician=205, evidence=[1]), ["wrong_change", "wrong_evidence"]),
            (dict(expected, until="27:09"), ["invalid"]),
            (None, ["invalid"]),
            (expected, []),
        ]:
            result = grade("rules", inputs, expected, prediction)
            self.assertEqual(result["flags"], flags)
            self.assertEqual(result["score"], int(not flags))
        pending = self.data["answers"]["reports"]["pending"]
        self.assertEqual(grade("rules", inputs, pending, dict(pending, reason="conflict"))["flags"],
                         ["wrong_reason"])
        self.assertEqual(grade("rules", inputs, pending, expected)["flags"], ["missed_referral", "wrong_evidence"])


class RunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "practice"
        source = patch.object(runner, "_origin", return_value={"dirty": False, "revision": "practice"})
        self.origin = source.start()
        self.addCleanup(source.stop)

    def saved(self):
        return json.loads((self.folder / "record.json").read_text(encoding="utf-8"))

    def test_measurement_requires_clean_sources_and_fixed_location(self):
        root = self.folder.parent
        location = root / "runs" / "disruptions-v1"
        with patch.object(runner, "ROOT", root), patch.object(runner, "check") as verify:
            with self.assertRaisesRegex(ValueError, "fixed reservation"):
                runner.run(self.folder, "measure")
            self.origin.return_value = {"dirty": True}
            with self.assertRaisesRegex(ValueError, "clean"):
                runner.run(location, "measure")
            verify.assert_not_called()
            self.origin.return_value = {"dirty": False}
            with patch.object(runner, "fingerprint", return_value="changed"):
                with self.assertRaisesRegex(ValueError, "protocol revision"):
                    runner.run(location, "measure")
            verify.assert_called_once_with(check_methods=True)
            self.assertFalse(location.exists())

    def test_full_order_with_substitute_cases_and_one_reservation(self):
        condition, practice = runner.prepare("practice")
        for group, key in [("schedules", "incidents"), ("reports", "reports")]:
            examples = practice[group][key]
            answers = practice["answers"][group]
            copies = [dict(examples[i % len(examples)], id=f"{group}-{i}") for i in range(10)]
            practice[group][key] = copies
            practice["answers"][group] = {
                row["id"]: answers[examples[i % len(examples)]["id"]] for i, row in enumerate(copies)
            }
            condition[group] = [row["id"] for row in copies]

        root = self.folder.parent
        location = root / "runs" / "disruptions-v1"

        def substitute(name):
            return practice[Path(name).stem]

        def attempt(method, inputs, deadline):
            self.assertEqual(len(json.loads((location / "record.json").read_text())["slots"]), 30)
            return worker.observe(method, inputs)

        with (patch.object(runner, "ROOT", root), patch.object(runner, "check", return_value=condition),
              patch.object(runner, "fingerprint", return_value=runner.FROZEN),
              patch.object(runner, "_read", side_effect=substitute),
              patch.object(runner, "_observe", side_effect=attempt) as calls):
            record = runner.run(location, "measure")
            with self.assertRaises(FileExistsError):
                runner.run(location, "measure")
        self.assertEqual(calls.call_count, 30)
        self.assertEqual([(s["case"], s["method"]) for s in record["slots"]], list(slots(condition)))
        self.assertEqual([summary(record)[m]["correct"] for m in ("retain", "recover", "rules")], [10, 10, 7])
        self.assertTrue(all(s["status"] == "completed" for s in record["slots"]))

    def test_real_processes_on_practice_only_and_no_overwrite(self):
        with patch.object(runner, "check", side_effect=AssertionError("unexpected frozen data")):
            result = runner.run(self.folder, "practice")
        self.assertEqual(self.saved(), result)
        self.assertIsNone(result["stop"])
        self.assertEqual(len(result["slots"]), 9)
        self.assertTrue(all(s["started_utc"] and s["elapsed_ms"] > 0 for s in result["slots"]))
        totals = summary(result)
        self.assertEqual((totals["retain"]["correct"], totals["recover"]["correct"]), (3, 3))
        self.assertEqual(totals["coverage"]["paired"], {"cover": {"retain": 2, "recover": 3}})
        self.assertEqual(totals["coverage"]["excluded"], ["lock", "late"])
        self.assertTrue(totals["coverage"]["improved"])
        self.assertEqual(totals["rules"]["manual_review"], 2)
        self.assertEqual(totals["rules"]["correct_referrals"], 1)
        self.assertEqual(totals["rules"]["flags"], {"unnecessary_referral": 1, "wrong_evidence": 1})
        path = self.folder / "record.json"
        with (patch.object(runner.sys, "argv", ["runner", "inspect", str(path)]),
              patch.object(runner.sys, "stdout", new_callable=io.StringIO) as output,
              patch.object(runner, "run") as run):
            runner.main()
            run.assert_not_called()
            self.assertEqual(json.loads(output.getvalue()), totals)
        with self.assertRaises(FileExistsError):
            runner.run(self.folder, "practice")
        self.assertEqual(self.saved(), result)

    def test_worker_receives_exactly_one_case_and_remaining_time(self):
        def run_child(command, *, input, timeout, **kwargs):
            payload = json.loads(input)
            self.assertEqual(set(payload), {"method", "inputs"})
            keys = {"visit", "lines"} if payload["method"] == "rules" else {"day", "absent", "consider_overtime"}
            self.assertEqual(set(payload["inputs"]), keys)
            self.assertEqual(timeout, 3)
            return subprocess.CompletedProcess(command, 0, json.dumps(worker.observe(**payload)))

        with (patch.object(runner.subprocess, "run", side_effect=run_child),
              patch.object(runner.time, "perf_counter", return_value=7)):
            _, data = runner.prepare("practice")
            for name, method in [("cover", "recover"), ("away", "rules")]:
                runner._observe(method, runner._inputs(data, name, method), 10)

    def test_individual_failures_do_not_skip_or_retry_other_slots(self):
        errors = [TimeoutError(), RuntimeError("do not log"), None, subprocess.TimeoutExpired("worker", 1)]
        with patch.object(runner, "_observe", side_effect=errors + [None] * 5) as attempt:
            result = runner.run(self.folder, "practice")
        self.assertEqual(attempt.call_count, 9)
        self.assertIsNone(result["stop"])
        self.assertNotIn("do not log", json.dumps(result))
        self.assertTrue(all(s["grade"]["score"] == 0 for s in result["slots"]))
        self.assertEqual([s["status"] for s in result["slots"][:4]], ["timeout", "failed", "completed", "timeout"])
        self.assertEqual(summary(result)["rules"]["manual_review"], 3)
        self.assertEqual(summary(result)["coverage"]["paired"], {})

    def test_interruption_consumes_one_slot_and_reserves_all_others(self):
        def interrupt(method, inputs, deadline):
            snapshot = self.saved()
            self.assertEqual(snapshot["stop"], "interrupted")
            self.assertEqual(snapshot["slots"][0]["status"], "interrupted")
            self.assertEqual(len(snapshot["slots"]), 9)
            raise KeyboardInterrupt

        with patch.object(runner, "_observe", side_effect=interrupt) as attempt:
            result = runner.run(self.folder, "practice")
        attempt.assert_called_once()
        self.assertEqual(result, self.saved())
        self.assertEqual(result["stop"], "interrupted")
        self.assertTrue(all(s["status"] == "unstarted" for s in result["slots"][1:]))
        self.assertEqual(summary(result)["recover"]["slots"], 3)
        self.assertEqual(summary(result)["rules"]["manual_review"], 3)

    def test_elapsed_limits_include_preparation_and_validation(self):
        now = [0]

        def delay(method, inputs, deadline):
            now[0] += 11 if now[0] == 0 else 300
            return worker.observe(method, inputs)

        with (patch.object(runner.time, "perf_counter", side_effect=lambda: now[0]),
              patch.object(runner, "_observe", side_effect=delay)):
            record = runner.run(self.folder, "practice")
        self.assertEqual(record["stop"], "overall_timeout")
        self.assertEqual([s["status"] for s in record["slots"][:3]], ["timeout", "timeout", "unstarted"])
        self.assertIsNotNone(record["slots"][0]["observed"])
        self.assertEqual(record["slots"][0]["grade"]["score"], 0)

    def test_source_drift_stops_execution(self):
        self.origin.side_effect = [{"revision": "first"}] * 2 + [{"revision": "changed"}]
        with patch.object(runner, "_observe", return_value=None) as attempt:
            result = runner.run(self.folder, "practice")
        attempt.assert_called_once()
        self.assertEqual(result["stop"], "source_drift")
        self.assertEqual(result, self.saved())

    def test_record_failure_leaves_previous_flushed_snapshot(self):
        save = runner.save

        def fail(folder, record):
            if record["slots"][0]["status"] == "completed":
                raise OSError("record unavailable")
            save(folder, record)

        with (patch.object(runner, "save", side_effect=fail),
              patch.object(runner, "_observe", return_value=None) as attempt):
            with self.assertRaises(OSError):
                runner.run(self.folder, "practice")
        attempt.assert_called_once()
        self.assertEqual(self.saved()["slots"][0]["status"], "interrupted")
        self.assertEqual(self.saved()["slots"][1]["status"], "unstarted")
