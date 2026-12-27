"""Check a non-editable install against the two pages built in the checkout."""

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path

from planner import board
from planner.board_session import Session

CHECKOUT = Path(__file__).resolve().parents[1]
LAUNCHER = Path(sys.executable).with_name("field-service-board.exe" if os.name == "nt" else "field-service-board")


def embedded(html):
    return json.loads(re.search(r'id="data">(.*?)</script>', html)[1])


def approval(option):
    return {"choice": option["choice"], "reschedule": [g["visit"] for g in option["gaps"]]}


class InstalledBoardTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(Path(board.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        self.cwd = base / "launch"
        self.cwd.mkdir()
        home = base / "test user"
        self.data = home / "Field Service Schedule Recovery"
        self.env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), PYTHONPATH="")

    def test_installed_previews_match_source(self):
        subprocess.run([LAUNCHER, "--help"], cwd=self.cwd, env=self.env, check=True)
        for name in ("board", "timeline"):
            subprocess.run([sys.executable, "-I", "-m", "planner." + name, "--no-open"],
                           cwd=self.cwd, env=self.env, check=True)
            path = f"dist/{name}.html"
            preview = (self.data / path).read_text(encoding="utf-8")
            self.assertEqual(preview, (CHECKOUT / path).read_text(encoding="utf-8"))
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_every_installed_option_reopens_as_previewed(self):
        checked = conflicts = 0
        # Each incident has one decision file. Give each rank its own history
        # so every alternative can be the first choice for that incident.
        for rank in range(3):
            folder = self.data / f"option-{rank + 1}"
            session = Session(board.ROOT, data_dir=folder)
            days = embedded(board.render(session))
            for name, day in days.items():
                for event in day["absences"] + day["overruns"]:
                    options = event["options"]
                    self.assertLessEqual(len(options), 3)
                    if rank >= len(options):
                        continue
                    with self.subTest(day=name, tech=event["tech"], ready=event["ready"], option=rank + 1):
                        conflicts += self.check_option(session, day, options, rank)
                        checked += 1
        self.assertEqual((checked, conflicts), (128, 172))

    def check_option(self, session, day, options, rank):
        chosen = options[rank]
        request = approval(chosen)
        status, receipt = session.save(request)
        self.assertEqual(status, 200, receipt)
        self.assertFalse(receipt["reused"])
        path = session.data_dir / receipt["path"]
        original = path.read_bytes()
        self.assertEqual(session.save(request), (200, {**receipt, "reused": True}))
        rejected = 0
        for other in options:
            if other is not chosen:
                self.assertEqual(session.save(approval(other))[0], 409)
                rejected += 1

        fresh = Session(board.ROOT, data_dir=session.data_dir)
        saved = embedded(board.render(fresh, saved=path.stem))["record"]
        self.assertNotIn("error", saved)
        self.assertEqual(saved["original"]["routes"], day["routes"])
        self.assertEqual(saved["plan"]["routes"], chosen["routes"])
        self.assertEqual(saved["plan"]["changes"], chosen["changes"])
        self.assertEqual(saved["uncovered"], request["reschedule"])
        self.assertEqual(saved["approved_at"], receipt["approved_at"])
        self.assertEqual(path.read_bytes(), original)
        return rejected

    @contextmanager
    def running(self, *args):
        with subprocess.Popen([LAUNCHER, "--no-open", *args], cwd=self.cwd, env=self.env,
                              text=True, stdout=subprocess.PIPE) as process:
            try:
                line = process.stdout.readline()
                self.assertTrue(line.startswith("Open http://127.0.0.1:"))
                origin = line.split()[1].rstrip("/")
                connection = HTTPConnection(origin.removeprefix("http://"), timeout=5)
                try:
                    yield connection, origin
                finally:
                    connection.close()
            finally:
                process.send_signal(signal.SIGINT)
                self.assertEqual(process.wait(timeout=10), 0)

    def page(self, connection, path):
        connection.request("GET", path)
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        html = response.read().decode()
        return embedded(html)

    @unittest.skipUnless(os.name == "posix", "Uses SIGINT to stop the console command")
    def test_approve_then_reopen_in_a_new_process(self):
        with self.running() as (connection, origin):
            day = self.page(connection, "/")["hall-repair"]
            option = day["absences"][0]["options"][0]
            body = json.dumps(approval(option))
            connection.request("POST", "/approve", body, {"Origin": origin, "Content-Type": "application/json"})
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            receipt = json.load(response)

        path = self.data / "local/board/hall-repair-absent-11.json"
        saved = path.read_bytes()
        self.assertEqual(list(self.cwd.iterdir()), [])
        self.cwd = self.cwd.parent / "restart"
        self.cwd.mkdir()
        self.env["HOME"] = str(self.cwd)
        with self.running("--data-dir", self.data) as (connection, _):
            entry, = self.page(connection, "/saved")["history"]
            record = self.page(connection, "/saved/" + entry["key"])["record"]
            self.assertEqual(record["approved_at"], receipt["approved_at"])
            self.assertEqual(record["original"]["routes"], day["routes"])
            self.assertEqual(record["plan"]["routes"], option["routes"])
        self.assertEqual(path.read_bytes(), saved)
        self.assertEqual(list(self.cwd.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
