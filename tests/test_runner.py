import json
import tempfile
import threading
import unittest
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from evaluation import local, practice, runner
from evaluation.__main__ import check
from evaluation.protocol import Briefing

CHANGE = {"action": "delay", "technician": 7, "until": "10:08"}
ORIGIN = {"revision": "test", "dirty": False, "fingerprint": "test"}


def reply(content=None, *, calls=None, finish="stop"):
    message = {"role": "assistant", "content": content, "reasoning_content": "private text"}
    if calls is not None:
        message["tool_calls"] = calls
    return {"model": "visit-reader", "choices": [{"message": message, "finish_reason": finish}],
            "usage": {"prompt_tokens": 101, "completion_tokens": 32}}


def tool(name="preview", args=CHANGE):
    call = {"id": "call-1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}
    return reply(calls=[call], finish="tool_calls")


def final(**changes):
    return reply(json.dumps(dict(practice.ANSWER, **changes)))


class Script:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.sent = []
        self.verify = Mock()

    def complete(self, body, deadline):
        self.sent.append(deepcopy(body))
        response = next(self.responses)
        if isinstance(response, BaseException):
            raise response
        return response() if callable(response) else response


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.condition = check()
        self.folders = 0
        git = patch.object(runner, "provenance", return_value=ORIGIN)
        self.origin = git.start()
        self.addCleanup(git.stop)

    def play(self, *responses, count=1, lines=practice.LINES, answer=practice.ANSWER):
        self.folders += 1
        self.folder = self.root / str(self.folders)
        self.server = Script(responses)
        reports = {f"practice{i}": lines for i in range(count)}
        record = runner.run(self.folder, self.condition, self.server, ORIGIN, practice.visit(),
                            reports, dict.fromkeys(reports, answer), mode="practice")
        self.assertEqual(self.saved(), record)
        self.record = record
        return record["slots"][1]

    def saved(self):
        return json.loads((self.folder / "record.json").read_text(encoding="utf-8"))

    def test_round_trip_has_fresh_inputs_bounded_settings_and_sanitized_records(self):
        slot = self.play(tool("inspect", {"technician": 7}), tool(), final(), final(), count=2)
        self.assertEqual(slot["outcome"], "correct")
        self.assertEqual([t["source"] for t in slot["tools"]], ["agent", "agent", "application"])
        self.assertEqual(slot["tools"][1]["arguments"], CHANGE)
        self.assertEqual(slot["requests"][2]["completion_tokens"], 32)
        self.assertEqual(self.server.verify.call_count, 4)
        self.assertEqual([s["method"] for s in self.record["slots"]], ["rules", "agent", "agent", "rules"])
        sent = self.server.sent
        self.assertEqual([len(s["messages"]) for s in sent], [2, 4, 6, 2])
        self.assertEqual(sent[0], sent[3])
        for request in sent:
            for key, value in self.condition["generation"].items():
                self.assertEqual(request[key], value)
            self.assertEqual(request["tools"], self.condition["tools"])
            self.assertEqual(request["messages"][0]["content"], self.condition["system"])
            self.assertEqual(json.loads(request["messages"][1]["content"]),
                             Briefing(practice.visit()).inputs(practice.LINES))
        response = sent[2]["messages"][-1]
        self.assertEqual(response["role"], "tool")
        self.assertEqual(json.loads(response["content"]), Briefing(practice.visit()).tool("preview", CHANGE))
        self.assertNotIn("private text", json.dumps([sent, self.record]))
        for text in ("call-1", "The part is here.", "prompt text"):
            self.assertNotIn(text, json.dumps(self.record))

    def test_application_preview_never_earns_agent_credit(self):
        slot = self.play(tool(args=dict(CHANGE, until="10:09")), final())
        self.assertEqual(slot["flags"], ["missing_preview"])
        self.assertEqual(slot["tools"][-1]["source"], "application")
        self.assertEqual(self.record["slots"][0]["tools"][0]["source"], "application")
        result = runner.summary(self.record)
        self.assertEqual(result["agent"]["correct"], 0)
        self.assertEqual(result["agent"]["interpretation_correct"], 1)
        self.assertEqual(result["rules"]["correct"], 1)
        wrong = self.play(final(until="10:09", evidence=[1]))
        self.assertEqual(wrong["flags"], ["wrong_change", "wrong_evidence", "missing_preview"])

    def test_referrals_need_no_tools(self):
        decision = dict(action="refer", technician=None, until=None, reason="uncertain", evidence=[1])
        slot = self.play(final(**decision), lines=["Tech 8 may leave early."], answer=decision)
        self.assertEqual(slot["tools"], [])
        self.assertEqual(runner.summary(self.record)["agent"]["correct_referrals"], 1)

    def test_malformed_replies_end_the_slot_immediately(self):
        duplicate = tool()
        duplicate["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = '{"x":0,"x":1}'
        calls = tool()["choices"][0]["message"]["tool_calls"]
        for response, code in [
            (duplicate, "invalid_arguments"), (tool("send private text"), "unknown_tool"),
            (tool("inspect", {"technician": "private text"}), "invalid_arguments"),
            (reply(calls=calls * 2, finish="tool_calls"), "malformed_tool"),
            (reply("mixed", calls=calls, finish="tool_calls"), "malformed_tool"),
            (reply("private text"), "invalid"), (reply('{"x":0,"x":1}'), "invalid"),
            (final(evidence=[True]), "invalid"), (reply("{}", finish="length"), "token_limit"),
            (dict(final(), choices=[]), "invalid_response"),
            (local.Failure("request_rejected"), "request_rejected"),
        ]:
            with self.subTest(code=code):
                slot = self.play(response, final())
                self.assertEqual(slot["outcome"], code)
                self.assertIsNone(slot["decision"])
                self.assertNotIn("private text", json.dumps(self.record))
                self.assertEqual(len(self.server.sent), 1)
                self.assertEqual(slot["score"], 0)

    def test_tool_error_and_limits(self):
        slot = self.play(tool(), tool(), tool(), final())
        self.assertEqual(slot["flags"], ["tool_limit", "tool_failure"])
        self.assertEqual(len(slot["tools"]), 2)
        self.assertEqual(len(self.server.sent), 3)
        with patch.object(Briefing, "tool", side_effect=RuntimeError("private text")):
            slot = self.play(tool(), final())
        self.assertEqual(slot["flags"], ["tool_error", "tool_failure"])
        self.assertEqual(len(self.server.sent), 1)
        self.assertNotIn("private text", json.dumps(self.record))
        slot = self.play(dict(final(), usage=None))
        self.assertIsNone(slot["requests"][0]["completion_tokens"])

    def test_reserve_before_execution_and_keep_every_slot_on_interrupt(self):
        def interrupt():
            saved = self.saved()
            self.before = saved
            raise KeyboardInterrupt

        slot = self.play(interrupt, count=12)
        self.assertEqual(self.before["revision"], ORIGIN["revision"])
        self.assertEqual(self.before["fingerprint"], ORIGIN["fingerprint"])
        self.assertEqual(self.before["slots"][1]["status"], "interrupted")
        self.assertIsNone(self.before["slots"][1]["requests"])
        self.assertEqual(slot["status"], "interrupted")
        self.assertIsNone(slot["requests"][0]["completion_tokens"])
        self.assertEqual(self.record["stop"], "interrupted")
        self.assertEqual(runner.summary(self.record)["agent"]["slots"], 12)
        self.assertEqual(sum(s["status"] == "unstarted" for s in self.record["slots"]), 22)
        with self.assertRaises(FileExistsError):
            runner.run(self.folder, self.condition, self.server, ORIGIN, {}, {}, {}, mode="practice")
        self.assertEqual(self.saved(), self.record)

    def test_failed_outcome_write_preserves_start_and_stops_before_next_slot(self):
        replace = runner.os.replace

        def write(source, dest):
            if json.loads(source.read_text())["slots"][1]["status"] == "completed":
                raise OSError("disk full")
            replace(source, dest)

        with patch.object(runner.os, "replace", side_effect=write), self.assertRaises(OSError):
            self.play(final(), final(), count=2)
        self.assertEqual(len(self.server.sent), 1)
        self.assertEqual(self.saved()["slots"][1]["status"], "interrupted")

    def test_lost_identity_unavailable_server_or_drift_stops_campaign(self):
        for error, code in [(dict(final(), model="other"), "runtime_mismatch"),
                            (local.Failure("server_unavailable", stop=True), "server_unavailable"),
                            (dict(final(), usage={"completion_tokens": 257}), "token_limit")]:
            with self.subTest(code=code):
                slot = self.play(error, count=2)
                self.assertEqual(slot["outcome"], code)
                self.assertEqual(self.record["stop"], code)
                self.assertEqual(self.record["slots"][2]["status"], "unstarted")
        self.origin.side_effect = [ORIGIN, dict(ORIGIN, fingerprint="changed")]
        self.assertEqual(self.play()["status"], "unstarted")
        self.assertEqual(self.record["stop"], "data_drift")

    def test_timeouts_include_failures_and_exclude_preflight_and_grading(self):
        now = 0
        original = Briefing.grade

        def grade(*args, **kwargs):
            nonlocal now
            now += 1
            return original(*args, **kwargs)

        def delayed():
            nonlocal now
            now += 60
            return final()

        with patch.object(local.time, "perf_counter", lambda: now), patch.object(Briefing, "grade", grade):
            slot = self.play(delayed, final(), count=2)
            self.assertEqual(slot["outcome"], "timeout")
            self.assertEqual(runner.summary(self.record)["agent"]["latency_ms"],
                             {"n": 2, "median": 30000, "max": 60000})
            self.condition["limits"]["campaign_seconds"] = 30
            self.play(delayed, count=2)
        self.assertEqual(self.record["stop"], "campaign_timeout")
        self.assertEqual(self.record["slots"][2]["status"], "unstarted")

    def test_measurement_requires_clean_checkout_before_launch(self):
        self.origin.return_value = dict(ORIGIN, dirty=True)
        with patch.object(runner, "launch") as launch, self.assertRaisesRegex(local.Failure, "dirty"):
            runner.execute(SimpleNamespace(mode="measure"))
        launch.assert_not_called()

    def test_full_schedule_with_substitute_inputs_and_no_second_launch(self):
        names = [f"lift{i}" for i in range(12)]
        condition = dict(self.condition, id="practice-set", reports=names)
        reports = [{"id": name, "lines": practice.LINES} for name in names]
        server = Script([tool("inspect", {"technician": 7}), tool(), final()] * 12)
        args = SimpleNamespace(mode="measure", model=None, engine=None, vendor=None)
        with (patch.object(runner, "ROOT", self.root),
              patch.object(runner, "check", return_value=condition),
              patch.object(runner, "_read", side_effect=[
                  practice.visit(), reports, dict.fromkeys(names, practice.ANSWER)
              ] * 2),
              patch.object(runner, "launch") as launch, patch("builtins.print")):
            launch.return_value.__enter__.return_value = server
            result = runner.execute(args)
            with self.assertRaisesRegex(local.Failure, "already_reserved"):
                runner.execute(args)
        launch.assert_called_once()
        self.assertIsNone(result["stop"])
        self.assertEqual(len(server.sent), 36)
        self.assertEqual(server.verify.call_count, 24)
        self.assertEqual([(s["report"], s["method"]) for s in result["slots"]],
                         list(runner.slots(condition)))
        self.assertEqual(sum(s["score"] for s in result["slots"]), 24)
        self.assertEqual(sum(t["source"] == "agent" for s in result["slots"] for t in s["tools"]), 24)

    def test_application_failure_keeps_valid_decision_and_secondary_flags(self):
        with patch.object(Briefing, "tool", side_effect=RuntimeError):
            slot = self.play(final(evidence=[1]))
        self.assertEqual(slot["score"], 0)
        self.assertEqual(slot["decision"]["evidence"], [1])
        self.assertEqual(slot["flags"], ["tool_error", "tool_failure", "wrong_evidence", "missing_preview"])


class TransportTests(unittest.TestCase):
    def test_authenticated_loopback_health_chat_and_no_redirects(self):
        requests = []
        responses = {
            "/health": {"status": "ok"}, "/v1/models": {"data": [{"id": "visit-reader"}]},
            "/props": {"default_generation_settings": {"n_ctx": 8192}, "chat_template": "tool_call"},
            "/v1/chat/completions": final(),
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, self.headers["Authorization"],
                                 self.rfile.read(int(self.headers.get("Content-Length", 0)))))
                if self.path not in responses:
                    self.send_response(302)
                    self.send_header("Location", "/health")
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(responses[self.path]).encode())

            do_POST = do_GET

            def log_message(self, *args):
                pass

        process = Mock()
        process.poll.return_value = None
        with HTTPServer(("127.0.0.1", 0), Handler) as httpd:
            worker = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
            worker.start()
            try:
                server = local.Server(process, httpd.server_port, "example", "visit-reader")
                deadline = local.time.perf_counter() + 10
                server.verify(deadline)
                self.assertEqual(server.complete({"test": True}, deadline), final())
                self.assertEqual([r[0] for r in requests], list(responses))
                self.assertEqual(json.loads(requests[-1][2]), {"test": True})
                self.assertTrue(all(r[1] == "Bearer example" for r in requests))
                responses["/props"]["default_generation_settings"]["n_ctx"] = 4096
                with self.assertRaisesRegex(local.Failure, "runtime_mismatch"):
                    server.verify(deadline)
                del responses["/v1/chat/completions"]
                with self.assertRaisesRegex(local.Failure, "server_unavailable"):
                    server.complete({}, deadline)
                self.assertEqual(requests[-1][0], "/v1/chat/completions")
            finally:
                httpd.shutdown()
                worker.join()

    def test_launch_checks_files_and_cleans_up_on_interrupt(self):
        condition = check()
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(local, "verify_file") as verify,
              patch.object(local.Server, "verify"),
              patch.object(local.subprocess, "Popen") as start):
            process = start.return_value
            process.poll.return_value = None
            with self.assertRaises(KeyboardInterrupt):
                with local.launch(condition, Path(tmp) / "model", Path(tmp), Path(tmp)) as server:
                    command = start.call_args.args[0]
                    self.assertEqual(command[command.index("--host") + 1], "127.0.0.1")
                    self.assertNotIn(server.key, command)
                    self.assertFalse(Path(command[command.index("--api-key-file") + 1]).exists())
                    self.assertEqual(command[command.index("--offline"):], condition["runtime"]["flags"])
                    raise KeyboardInterrupt
            self.assertEqual(verify.call_count, 9)
            process.terminate.assert_called_once()
            process.wait.assert_called_once()
