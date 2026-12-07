"""Faults injected from outside: a failing model server in front of the real command line."""
import http.server
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest

HAS_ANTHROPIC = importlib.util.find_spec("anthropic") is not None
ROOT = pathlib.Path(__file__).resolve().parent.parent
OVERFLOW = (400, json.dumps({"error": {"code": "context_length_exceeded"}}))


def reply(content=None, command=None):
    calls = [{"id": "c", "type": "function",
              "function": {"name": "bash", "arguments": json.dumps({"command": command})}}] if command else None
    return 200, json.dumps({"choices": [{"message": {"content": content, "tool_calls": calls}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 10, "completion_tokens": 5}})


DONE = reply("all done")


class FaultyServer:
    """Answers each request with the next item of ``script``: (status, body), "close" or "half"."""

    def __init__(self, script):
        self.requests = requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                item = script[min(len(requests), len(script)) - 1]
                if item == "close":
                    return
                status, body = (200, '{"choices": [') if item == "half" else item
                self.send_response(status)
                self.send_header("Content-Length", str(len(body) + (1000 if item == "half" else 0)))
                self.end_headers()
                self.wfile.write(body.encode())

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class CommandLine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = pathlib.Path(tmp.name).resolve()
        self.work, self.home = base / "work", base / "home"
        self.work.mkdir()
        (self.home / ".config" / "h2609").mkdir(parents=True)

    def run_cli(self, *flags, server=None, **environment):
        if server is not None:
            (self.home / ".config" / "h2609" / "models.json").write_text(json.dumps({"models": {"m": {
                "provider": "openai-compatible", "base_url": server.url, "context_window": 32000, "max_tokens": 100}}}))
            flags = ("--model", "m", *flags)
        keep = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        return subprocess.run([sys.executable, "-m", "h2609.cli", "--mode", "bypass", "--no-sandbox", *flags, "task"],
                              cwd=self.work, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90,
                              env={**keep, "HOME": str(self.home), "PYTHONPATH": str(ROOT), **environment})

    def serve(self, *script):
        server = FaultyServer(list(script))
        self.addCleanup(server.close)
        return server, self.run_cli(server=server)

    def assert_reported(self, done, reason):
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertRegex(done.stderr, rf"(?s)\[error: .*{reason}.*; \d+ turns; cost ")
        self.assertIn("[action log: ", done.stderr)


class ProviderFaults(CommandLine):
    def test_req04_a_passing_fault_does_not_end_the_run(self):
        for fault in ((429, "slow down"), (503, "busy"), "close", "half"):
            with self.subTest(fault=fault):
                server, done = self.serve(fault, DONE)
                self.assertEqual((done.returncode, done.stdout, len(server.requests)), (0, "all done\n", 2), done.stderr)

    def test_req04_a_fault_that_stays_ends_the_run_with_its_reason_after_three_tries(self):
        server, done = self.serve(reply(command="echo hi"), (503, "still busy"))
        self.assert_reported(done, "HTTP 503: still busy")
        self.assertIn("; 1 turns;", done.stderr)   # what was done before the fault is in the summary
        self.assertEqual(len(server.requests), 4)

    def test_req04_a_fault_that_will_not_pass_is_not_tried_again(self):
        for fault, reason in (((401, "bad key"), "HTTP 401: bad key"), ((200, "<html>"), "not a chat completion"),
                              ((200, "[]"), "not a chat completion")):
            with self.subTest(fault=fault):
                server, done = self.serve(fault)
                self.assert_reported(done, reason)
                self.assertEqual(len(server.requests), 1)

    def test_req04_a_server_that_is_down_is_reported(self):
        server = FaultyServer([DONE])
        server.close()
        self.assert_reported(self.run_cli(server=server), "refused")

    def test_req16_an_overflow_is_compacted_and_one_that_stays_is_reported(self):
        work = [reply(command=f"echo {i}") for i in range(4)]
        server, done = self.serve(*work, OVERFLOW, reply("SUMMARY"), DONE)
        self.assertEqual((done.returncode, done.stdout), (0, "all done\n"), done.stderr)
        self.assertIn("SUMMARY", json.dumps(server.requests[-1]))
        self.assert_reported(self.serve(OVERFLOW)[1], "does not fit the context window")

    @unittest.skipUnless(HAS_ANTHROPIC, "the anthropic library is not installed in this interpreter")
    def test_req03_without_credentials_the_run_says_so(self):
        self.assert_reported(self.run_cli(), "authentication")

    @unittest.skipUnless(HAS_ANTHROPIC, "the anthropic library is not installed in this interpreter")
    def test_req04_the_native_adapter_reports_a_refused_key_and_a_request_that_is_too_large(self):
        refused = json.dumps({"type": "error", "error": {"type": "invalid_request_error", "message": "refused"}})
        for script, reason in (([(401, refused)], "refused"),
                               ([(400, refused), (200, '{"input_tokens": 100}')], "refused"),
                               ([(400, refused), (200, '{"input_tokens": 2000000}')], "does not fit the context window")):
            with self.subTest(script=script):
                server = FaultyServer(script)
                self.addCleanup(server.close)
                self.assert_reported(self.run_cli(ANTHROPIC_API_KEY="test", ANTHROPIC_BASE_URL=server.url[:-3]), reason)
                self.assertEqual(len(server.requests), len(script))


if __name__ == "__main__":
    unittest.main()
