"""Commands run without the user's secrets (REQ-20)."""
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from h2609 import sandbox
from h2609.cli import build_agent
from h2609.provider import Response, ScriptedModel, text, tool_use
from h2609.tools import builtin_tools
from tests.test_faults import DONE, CommandLine, FaultyServer, reply

SECRET = {"ANTHROPIC_API_KEY": "fake-key", "DATABASE_URL": "postgres://u:fake-key@h/d", "SSH_AUTH_SOCK": "/fake-key"}


class Secrets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = pathlib.Path(tmp.name).resolve()
        self.work = self.home / "work"
        (self.work / ".git").mkdir(parents=True)
        patch = mock.patch.dict(os.environ, {**SECRET, "HOME": str(self.home), "LC_ALL": "C", "WANTED": "passed on"})
        patch.start()
        self.addCleanup(patch.stop)

    def output(self, command, **options):
        model = ScriptedModel([Response([tool_use("c", "bash", command=command)], "tool_use"), Response([text("done")])])
        own = self.home / "own"
        own.mkdir(exist_ok=True)
        (own / "policy.toml").write_text("common_commands = true\n")
        build_agent(model, self.work, user_dir=own, **options).run("task")
        return model.requests[1]["messages"][-1]["content"][0]["content"]

    def test_req20_a_command_gets_ordinary_variables_and_no_secret(self):
        boxes = [False] + ([True] if sandbox.platform_sandbox() else [])
        for box in boxes:
            for mode in ("plan", "default", "bypass"):
                with self.subTest(sandbox=box, mode=mode):
                    shown = self.output("printenv", mode=mode, sandbox=box)
                    self.assertIn("exit=0", shown)
                    self.assertNotIn("fake-key", shown)
                    self.assertNotIn("WANTED", shown)
                    for line in (f"HOME={self.home}", "LC_ALL=C", "PATH=", "TMPDIR="):
                        self.assertIn(line, shown)

    def test_req20_the_tools_without_a_sandbox_object_do_the_same(self):
        self.assertNotIn("fake-key", builtin_tools(self.work)["bash"].run(command="printenv"))

    def test_req20_a_variable_the_user_names_is_passed_and_no_other(self):
        shown = self.output("printenv", sandbox=False, pass_env=["WANTED", "NOT_SET"])
        self.assertIn("WANTED=passed on", shown)
        self.assertNotIn("fake-key", shown)

    def test_req20_the_finish_check_gets_no_secret_either(self):
        agent = build_agent(ScriptedModel([]), self.work, sandbox=False, check="printenv")
        self.assertNotIn("fake-key", agent.finish_check()[1])

    @unittest.skipUnless(sandbox.platform_sandbox(), "no sandbox on this system")
    def test_req20_credential_files_cannot_be_read(self):
        for name in (".config/h2609/mcp.json", ".git-credentials", ".config/git/credentials", ".pypirc",
                     ".azure/token", ".cargo/credentials.toml", ".ssh/id"):
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fake-key")
            with self.subTest(file=name):
                self.assertNotIn("fake-key", self.output(f"cat ~/{name}"))
        (self.home / ".config/h2609/skill.md").write_text("a skill's own file")
        self.assertIn("own file", self.output("cat ~/.config/h2609/skill.md"))


class FromTheCommandLine(CommandLine):
    def test_req20_the_model_server_is_sent_only_the_variable_the_user_named(self):
        server = FaultyServer([reply(command="printenv"), DONE])
        self.addCleanup(server.close)
        done = self.run_cli("--pass-env", "WANTED", server=server, WANTED="passed on", OTHER_API_KEY="fake-key")
        self.assertEqual(done.returncode, 0, done.stderr)
        sent = str(server.requests)
        self.assertIn("WANTED=passed on", sent)
        self.assertNotIn("fake-key", sent)


if __name__ == "__main__":
    unittest.main()
