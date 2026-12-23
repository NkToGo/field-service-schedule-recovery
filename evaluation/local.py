"""Dedicated, authenticated loopback transport for the frozen reader."""

import http.client
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Timer

from .__main__ import verify_file
from .protocol import decode

HOST = "127.0.0.1"
MAX_BYTES = 2 * 1024 * 1024


class Failure(Exception):
    """Only fixed error codes may cross into the run record."""

    def __init__(self, code, *, stop=False):
        super().__init__(code)
        self.code = code
        self.stop = stop


def remaining(deadline):
    seconds = deadline - time.perf_counter()
    if seconds <= 0:
        raise Failure("timeout")
    return seconds


def _disconnect(sock):
    # A peer sending a byte at a time can outlive an ordinary socket timeout.
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class Server:
    def __init__(self, process, port, key, alias):
        self.process = process
        self.port = port
        self.key = key
        self.alias = alias

    def _request(self, path, deadline, body=None):
        if self.process.poll() is not None:
            raise Failure("server_unavailable", stop=True)
        connection = http.client.HTTPConnection(HOST, self.port, timeout=remaining(deadline))
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        try:
            connection.connect()
            timer = Timer(remaining(deadline), _disconnect, (connection.sock,))
            timer.start()
            try:
                # Direct connection only. Never follow redirects or use proxy settings.
                data = None if body is None else json.dumps(body, allow_nan=False).encode()
                connection.request("GET" if body is None else "POST", path, data, headers)
                response = connection.getresponse()
                if response.status != 200:
                    if response.status in (400, 413, 422):
                        raise Failure("request_rejected")
                    raise Failure("server_unavailable", stop=True)
                raw = response.read(MAX_BYTES + 1)
            finally:
                timer.cancel()
        except TimeoutError:
            raise Failure("timeout") from None
        except (OSError, http.client.HTTPException):
            remaining(deadline)
            raise Failure("transport_error", stop=True) from None
        finally:
            connection.close()
        remaining(deadline)
        if len(raw) > MAX_BYTES:
            raise Failure("response_too_large")
        try:
            return decode(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise Failure("invalid_response") from None

    def verify(self, deadline):
        try:
            if self._request("/health", deadline)["status"] != "ok":
                raise Failure("server_unavailable", stop=True)
            models = self._request("/v1/models", deadline)["data"]
            props = self._request("/props", deadline)
            if ([m["id"] for m in models] != [self.alias]
                    or props["default_generation_settings"]["n_ctx"] != 8192
                    or "tool_call" not in props["chat_template"]):
                raise Failure("runtime_mismatch", stop=True)
        except (KeyError, TypeError):
            raise Failure("runtime_mismatch", stop=True) from None

    def complete(self, body, deadline):
        return self._request("/v1/chat/completions", deadline, body)


@contextmanager
def launch(condition, model, engine, vendor):
    runtime = condition["runtime"]
    verify_file(model, runtime["model_sha256"])
    for name, digest in runtime["engine_sha256"].items():
        verify_file(engine / name, digest)

    env = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_ARG_")}
    if vendor:
        env["PATH"] = str(vendor.resolve(strict=True)) + os.pathsep + env["PATH"]
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as folder:
        key = secrets.token_urlsafe(32)
        key_file = Path(folder) / "server.key"
        key_file.write_text(key + "\n", encoding="ascii")
        command = [
            str((engine / "llama-server.exe").resolve()), "--model", str(model.resolve()),
            "--host", HOST, "--port", str(port), "--api-key-file", str(key_file),
            *runtime["flags"],
        ]
        process = subprocess.Popen(
            command, cwd=engine, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            server = Server(process, port, key, condition["generation"]["model"])
            deadline = time.perf_counter() + 120
            while process.poll() is None:
                try:
                    server.verify(deadline)
                except Failure as exc:
                    if exc.code not in ("transport_error", "server_unavailable"):
                        raise
                    time.sleep(min(0.25, remaining(deadline)))
                else:
                    key_file.unlink()
                    yield server
                    return
            raise Failure("startup_failed", stop=True)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
