"""What the command line checks before it starts, and what its log holds."""
import glob
import json
import os
import pathlib
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from h2609 import sandbox
from h2609.actionlog import ActionLog, verify
from h2609.cli import build_agent
from h2609.provider import Response, ScriptedModel, text, tool_use
from tests.test_acp import Client, Workdir
from tests.test_faults import DONE, ROOT, CommandLine, FaultyServer, reply


class EveryCall(Workdir):
    def logged(self, *calls, **options):
        log = ActionLog(self.dir / "run.jsonl")
        build_agent(ScriptedModel([Response(list(calls), "tool_use"), Response([text("done")])]), self.dir, log=log,
                    sandbox=False, **options).run("task")
        self.assertTrue(verify(log.path)[0])
        return [json.loads(line) for line in log.path.read_text().splitlines()]

    def test_req21_a_call_that_is_malformed_is_logged_as_refused(self):
        entries = self.logged(tool_use("a", "no_such_tool", x=1), tool_use("b", "bash", cmd="ls"), tool_use("c", "bash"),
                              {"type": "tool_use", "id": "d", "name": "bash", "input": ["ls"]})
        self.assertEqual([(e["kind"], e["call"], e["effect"], e["rule"]) for e in entries],
                         [("decision", c, "deny", "malformed-call") for c in "abcd"])
        self.assertIn("cmd", entries[1]["reason"])
        self.assertEqual(entries[0]["args"], {"x": 1})

    def test_req21_a_question_that_fails_is_logged_as_refused(self):
        def broken(tool, args):
            raise EOFError("the terminal went away")
        entries = self.logged(tool_use("a", "write_file", path="new.txt", content="x"), ask=broken)
        self.assertEqual([(e["effect"], e["rule"]) for e in entries], [("deny", "policy-error")])
        self.assertFalse((self.dir / "new.txt").exists())


class OverTheProtocol(CommandLine):
    def test_req21_each_editor_session_has_its_own_log_and_prints_its_hash(self):
        server = FaultyServer([reply(command="echo one"), DONE, reply(command="echo two"), DONE])
        self.addCleanup(server.close)
        self.run_cli("--help", server=server)   # writes the model entry
        (self.home / ".config" / "h2609" / "policy.toml").write_text("common_commands = true\n")
        process = subprocess.Popen([sys.executable, "-m", "h2609.cli", "--acp", "--no-sandbox", "--model", "m"], text=True,
                                   cwd=self.work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env={**os.environ, "HOME": str(self.home), "PYTHONPATH": str(ROOT)})
        lines = queue.Queue()
        threading.Thread(target=lambda: [lines.put(line) for line in process.stdout], daemon=True).start()

        def send(line):
            process.stdin.write(line)
            process.stdin.flush()
        client = Client(send, lines)
        for words in ("first", "second"):
            _, session = client.open(self.work)
            self.assertIn("result", client.prompt(session, words))
        process.stdin.close()
        errors = process.stderr.read()
        process.wait(20)
        process.stdout.close()
        process.stderr.close()
        logs = sorted(glob.glob(str(self.home / ".local/state/h2609/runs/*-*-*.jsonl")))
        self.assertEqual(len(logs), 2)
        commands = []
        for path in logs:
            ok, found = verify(path)
            self.assertTrue(ok)
            self.assertIn(f"[action log: {path}; 2 entries; final hash {found.split()[-1]}]", errors)
            commands.append(json.loads(pathlib.Path(path).read_text().splitlines()[0])["args"]["command"])
        self.assertEqual(sorted(commands), ["echo one", "echo two"])


class Repeats(Workdir):
    def test_req31_in_an_editor_the_person_is_asked_whether_to_go_on(self):
        same = [Response([tool_use(f"r{i}", "read_file", path="a.txt")], "tool_use") for i in range(4)]
        for option, reason in (("yes", "end_turn"), ("no", "max_turn_requests")):
            with self.subTest(answer=option):
                client, _ = self.local([*same, Response([text("done")])],
                                       on_permission=lambda c, r: {"outcome": "selected", "optionId": option})
                _, session = client.open(self.dir)
                self.assertEqual(client.prompt(session, "go")["result"], {"stopReason": reason})
                self.assertEqual(len(client.permissions), 1)
                self.assertIn("same tool call three times", client.permissions[0]["toolCall"]["title"])
                self.assertEqual([o["optionId"] for o in client.permissions[0]["options"]], ["yes", "no"])


class Start(CommandLine):
    def test_req22_a_wrong_rule_stops_the_start_with_its_reason(self):
        own = self.home / ".config" / "h2609"
        (own / "mcp.json").write_text(json.dumps({"servers": {"s": {"command": ["touch", str(self.work / "started")]}}}))
        for rules, reason in (('[[rule]]\nid = "r"\ntool = "bash"\neffect = "allow"\ncommand = "^ls$"\nmatch = ["pwd"]\n'
                               'no_match = ["x"]\n', "r"), ("not toml [", "policy.toml")):
            (own / "policy.toml").write_text(rules)
            for flags in ((), ("--acp",)):
                with self.subTest(rules=rules, flags=flags):
                    server = FaultyServer([DONE])
                    self.addCleanup(server.close)
                    done = self.run_cli(*flags, server=server)
                    self.assertEqual(done.returncode, 2, done.stderr)
                    self.assertNotIn("Traceback", done.stderr)
                    self.assertIn(reason, done.stderr)
                    self.assertEqual(server.requests, [])
                    self.assertFalse((self.work / "started").exists(), "an MCP server was started")

    def test_req20_a_sandbox_that_is_installed_but_does_not_start_is_reported(self):
        fake = self.home / "bwrap"
        fake.write_text("#!/bin/sh\necho 'bwrap: setting up uid map: Permission denied' >&2\nexit 1\n")
        fake.chmod(0o755)
        with mock.patch.object(sandbox, "platform_sandbox", return_value="bubblewrap"), \
                mock.patch.object(sandbox, "BWRAP", str(fake)):
            self.assertIn("setting up uid map", sandbox.problem(self.work))
        with mock.patch.object(sandbox, "platform_sandbox", return_value=None):
            self.assertIn("no sandbox on this system", sandbox.problem(self.work))
        if sandbox.platform_sandbox():
            self.assertEqual(sandbox.problem(self.work), "")

    def test_req20_the_temporary_directory_is_removed_at_the_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = FaultyServer([reply(command="echo $TMPDIR > where; touch $TMPDIR/left"), DONE])
            self.addCleanup(server.close)
            self.assertEqual(self.run_cli(server=server, TMPDIR=tmp).returncode, 0)
            where = pathlib.Path((self.work / "where").read_text().strip())
            self.assertIn("h2609-", where.name)
            self.assertFalse(where.exists())


if __name__ == "__main__":
    unittest.main()
