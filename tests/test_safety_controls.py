"""Cases from the independent test of the safety controls: each one got past a control before it was fixed."""
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

from h2609 import actionlog, mcp, shellsplit, skillscan
from h2609.policy import DEFAULT_POLICY, Policy, PolicyError, Rule, load_rules
from h2609.sandbox import Sandbox
from h2609.tools import builtin_tools


class Commands(unittest.TestCase):
    def setUp(self):
        self.rules = load_rules(DEFAULT_POLICY)

    def effect(self, command, mode="default"):
        return Policy(self.rules, mode, workdir="/w", sandboxed=True).decide("bash", {"command": command}).effect

    def test_req18_text_hidden_from_the_reader_is_not_taken_for_a_read_only_command(self):
        for command in ("ls # don't\ntouch x # don't", 'echo "$((touch x); true)"', "function cat { touch x; }; cat",
                        "find a ';' echo -delete", "rg x ';' echo . --pre=./run", "cat <(touch x)",
                        'echo "$(ls # )\ntouch x\n)"', "echo $(case a in a) touch x;; esac)", "(( 1 # )); touch x",
                        "> x ls", "ls &>/dev/null touch x"):
            with self.subTest(command):
                self.assertEqual(self.effect(command), "ask")
                self.assertEqual(self.effect(command, "plan"), "deny")

    def test_req18_a_word_the_shell_may_turn_into_an_option_is_not_covered_by_an_allow_rule(self):
        for command in ("find a -del*", "find *", "git diff -*", "git diff --out{put=x,}", "rg x *", "rg x ?-pre", "rg x a$X",
                        'rg x "$X"', "pytest *", "python3 -m unittest [a-z]*", "git -C sub status"):
            with self.subTest(command):
                self.assertEqual(self.effect(command), "ask")

    def test_req18_ordinary_read_only_commands_are_still_allowed(self):
        for command in ("ls *.py", "rg 'a|b' ./src/*.py", "find . -name '*.py'", "grep -n \"it's\" a # it's a note\nls",
                        "echo $((1+2))", "git log --oneline | head -3", "cat a 2>/dev/null || true", "ls &> /dev/null",
                        'echo "$(git status)"', "find . \\( -name a -o -name b \\)", "python3 -m unittest 2>&1 | tail -5"):
            with self.subTest(command):
                self.assertEqual(self.effect(command), "allow")

    def test_req23_the_floor_holds_for_other_spellings_of_a_command(self):
        for command in ("bash -lc 'reboot'", "sh -ec 'reboot'", "bash -c -x reboot", "bash -o pipefail -c reboot",
                        "timeout 5s reboot", "timeout -k 1 5 reboot", "env -u X reboot", "env A=1 reboot", "time -p reboot",
                        "setsid reboot", "stdbuf -o0 reboot", "find . -exec reboot {} +", "find . -exec reboot \\;", "cat <(reboot)",
                        "> out reboot", "function f { reboot; }; f", "ls # don't\nreboot # don't", 'echo "$((reboot); true)"',
                        "{reboot,x}", "/sbin/reboo? x", "REBOOT", "/sbin/Reboot", "coproc reboot", "X=reboot; bash -c \"$X\"",
                        "env -S 'reboot now'", "timeout --unknown 5 reboot"):
            with self.subTest(command):
                self.assertEqual(self.effect(command, "bypass"), "deny")
        for command in ("timeout 5 ls", "bash -lc 'ls -la'", "env -u X ls", "nice -n 5 ls", "echo reboot # reboot"):
            with self.subTest(command):
                self.assertEqual(self.effect(command, "bypass"), "allow")

    def test_req34_words_keep_what_was_quoted(self):
        self.assertEqual(shellsplit.split("a ';' b"), [["a", ";", "b"]])
        self.assertEqual(shellsplit.split("> out a b"), [["a", "b", ">", "out"]])
        self.assertEqual(shellsplit.split("a # b\nc"), [["a"], ["c"]])

    def test_req20_an_address_rule_covers_every_address_in_the_command(self):
        import re
        allow = Rule(id="ok", tool="bash", effect="allow", network=True, url=re.compile(r"^https://ok\.example/"))
        deny = Rule(id="bad", tool="bash", url=re.compile(r"^https://bad\.example/"))
        policy = Policy((allow, deny), workdir="/w")
        for command, network in (("curl https://ok.example/a", True), ("curl HTTPS://OK.example/a", True),
                                 ("curl https://ok.example/a https://other.example/", False),
                                 ("curl https://ok.example/a # don't\ncurl https://other.example/ # don't", False)):
            with self.subTest(command):
                self.assertEqual(policy.network_allowed(command), network)
        for command in ("wget HTTPS://bad.example/x", "curl --url=https://bad.example/x"):
            with self.subTest(command):
                self.assertEqual(policy.decide("bash", {"command": command}).rule, "bad")

    def test_req19_expansions_is_only_for_an_allow_rule_with_a_command(self):
        with tempfile.TemporaryDirectory() as d:
            file = pathlib.Path(d, "p.toml")
            file.write_text('[[rule]]\nid = "a"\ntool = "bash"\neffect = "deny"\nexpansions = true\ncommand = "^a"\n'
                            'match = ["a"]\nno_match = ["b"]\n')
            with self.assertRaisesRegex(PolicyError, "expansions needs"):
                load_rules(file)


class Files(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = pathlib.Path(directory.name).resolve()
        self.home, self.work = root / "home", root / "work"
        (self.home / ".ssh").mkdir(parents=True)
        self.work.mkdir()
        patch = mock.patch.dict(os.environ, HOME=str(self.home))
        patch.start()
        self.addCleanup(patch.stop)

    def test_req23_credentials_are_closed_in_any_letter_case(self):
        path = str(self.home / ".SSH" / "id_test")
        for mode in ("default", "plan", "bypass"):
            policy = Policy(load_rules(DEFAULT_POLICY), mode, workdir=self.work)
            self.assertEqual(policy.decide("read_file", {"path": path}).rule, "floor-ssh-files")
        with self.assertRaisesRegex(PermissionError, "credential directory"):
            Sandbox(self.work, self.work).check_read(pathlib.Path(path))

    def test_req18_the_policy_and_the_file_tools_read_a_path_alike(self):
        (self.work / "~").symlink_to(self.home / ".ssh")
        builtin_tools(self.work)["write_file"].run(path="~/note", content="x")
        self.assertTrue((self.home / "note").exists())
        self.assertFalse((self.home / ".ssh" / "note").exists())


class FakeServer:
    def __init__(self, name, *tools, **_):
        self.name, self.tools = name, tools

    def list_tools(self):
        return [{"name": tool} for tool in self.tools]

    def call(self, tool, arguments):
        return tool, arguments

    def close(self):
        pass


class Servers(unittest.TestCase):
    def test_req28_an_argument_cannot_choose_another_tool(self):
        tool = mcp.tools_of(FakeServer("srv", "read", "delete"))["mcp__srv__read"]
        self.assertEqual(tool.run(_tool="delete", tool="delete", server="x"),
                         ("read", {"_tool": "delete", "tool": "delete", "server": "x"}))

    def test_req28_two_tools_never_share_a_name(self):
        for names in (("get.item", "get_item"), ("x" * 70 + "_read", "x" * 70 + "_delete")):
            with self.assertRaisesRegex(mcp.McpError, "both be named"):
                mcp.tools_of(FakeServer("srv", *names))
        offered = {"a": ("b__c",), "a__b": ("c",)}
        with tempfile.TemporaryDirectory() as d:
            config = pathlib.Path(d, "mcp.json")
            config.write_text(json.dumps({"servers": {name: {"command": [sys.executable]} for name in offered}}))
            warnings = []
            with mock.patch.object(mcp, "Server", lambda name, *_: FakeServer(name, *offered[name])):
                servers, tools = mcp.connect(config, warnings.append)
        self.assertEqual(([s.name for s in servers], list(tools)), (["a"], ["mcp__a__b__c"]))
        self.assertIn("another server already has a tool named mcp__a__b__c", warnings[0])


class Evidence(unittest.TestCase):
    def test_req29_a_script_that_begins_like_a_picture_is_not_taken_for_one(self):
        with tempfile.TemporaryDirectory() as d:
            for name, expected in (("run.sh", ["not-text"]), ("logo.gif", [])):
                file = pathlib.Path(d, name)
                file.write_bytes(b"GIF89a=1\n# \xff\n")
                self.assertEqual([f.rule for f in skillscan._scan(name, file.read_bytes(), ())], expected)

    def test_req21_a_name_given_twice_in_an_entry_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            log = actionlog.ActionLog(pathlib.Path(d, "log"))
            log.record("decision", "bash", {"command": "ls"}, effect="allow")
            self.assertTrue(actionlog.verify(log.path)[0])
            log.path.write_text(log.path.read_text().replace("{", '{"effect": "deny", ', 1))
            self.assertFalse(actionlog.verify(log.path)[0])


if __name__ == "__main__":
    unittest.main()
