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

CHECKOUT = Path(__file__).resolve().parents[1]
LAUNCHER = Path(sys.executable).with_name("field-service-board.exe" if os.name == "nt" else "field-service-board")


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
        return json.loads(re.search(r'id="data">(.*?)</script>', html)[1])

    @unittest.skipUnless(os.name == "posix", "Uses SIGINT to stop the console command")
    def test_approve_then_reopen_in_a_new_process(self):
        with self.running() as (connection, origin):
            day = self.page(connection, "/")["hall-repair"]
            option = day["absences"][0]["options"][0]
            body = json.dumps({"choice": option["choice"], "reschedule": []})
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
