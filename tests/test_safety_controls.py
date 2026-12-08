"""Cases from the independent test of the safety controls: each one got past a control before it was fixed."""
import json
import os
import pathlib
import plistlib
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from h2609 import actionlog, mcp, sandbox, shellsplit, skillscan
from h2609.policy import DEFAULT_POLICY, Policy, PolicyError, Rule, load_rules
from h2609.sandbox import Sandbox, SandboxError
from h2609.tools import builtin_tools


class Commands(unittest.TestCase):
    def setUp(self):
        self.rules = load_rules(DEFAULT_POLICY)

    def effect(self, command, mode="default"):
        return Policy(self.rules, mode, workdir="/w", sandboxed=True, common=True).decide("bash", {"command": command}).effect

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
                        "ls \\\n  -la", "cd . && ls", "pytest -q; echo \"exit: $?\"", "echo $?",
                        'grep -E "foo$|bar" a', "date +%F", "ls &&\n  # note\n  cat a", "git log --oneline | head -3", "cat a 2>/dev/null || true", "ls &> /dev/null",
                        'grep "$HOME/x" a; echo "cost: \\$5"', "find . \\( -name a -o -name b \\)", "python3 -m unittest 2>&1 | tail -5"):
            with self.subTest(command):
                self.assertEqual(self.effect(command), "allow")

    def test_req18_a_rule_allows_only_plain_lines(self):
        for line in ('echo "$\\\n(touch x)"', "find d &\\\n>/dev/null cat -delete", "CI=(ls)ls touch x", "CI=(ls)# touch x",
                     "CI=(ls; fi) echo x \\\n touch x", "CI=(ls; ls) echo '\ntouch x\n'", "[[ ls -eq 'a[$(touch x)]' ]]",
                     "for ls in 'a[$(touch x)]'; do ls $((ls)); done", "for ls in a; do ls ${!ls}; done", "echo $((PATH=5)); ls",
                     "echo $((HOME=5)); git status", "echo &>>/dev/null touch x", "echo hi >&\u0663", "cd sub/link/.. && git status",
                     'echo "$(ls)"', "echo `ls`", "ls & ls", "(ls)", "{ ls; }", "! ls", "time ls", "ls ${HOME}", "ls |", "ls ;; ls", "ls\rls",
                     "find . -name -{},o,delete}", "git log --author -{},-output=x}", "rg -e -{},-pre=./run} x a", "ls {}", "pytest @a",
                     "ls 'a\nb'", "ls a\\\nb", "ls < a", "ls 2>&3"):
            with self.subTest(line):
                self.assertEqual(self.effect(line), "ask")
                self.assertEqual(self.effect(line, "plan"), "deny")

    def test_req18_every_kind_of_line_outside_the_plain_form_is_left_to_the_person(self):
        everything = (Rule(id="all", tool="bash", effect="allow", read_only=True, expansions=True, network=True,
                           command=re.compile("")),)
        policy = Policy(everything, workdir="/w")
        self.assertEqual(policy.decide("bash", {"command": "a; b"}).effect, "allow")
        self.assertTrue(policy.network_allowed("a; b"))
        for line in ("a $(b)", "a & b", "(a)", "if a; then b; fi", "a $((1))", "a ${b}", "a > f", "a >/dev/nullx", "time a", "a \u00e9", "a \u0663"):
            with self.subTest(line):
                self.assertEqual(policy.decide("bash", {"command": line}).rule, "not-plain")
                self.assertFalse(policy.network_allowed(line))
        self.assertFalse(any(map(shellsplit.plain, ("coproc a", "function a", "a $X\u00e9"))))
        answered = Policy(everything, workdir="/w", ask=lambda *_: "always")
        self.assertTrue(answered.check("bash", {"command": "a $(b)"}).allowed)
        self.assertEqual(answered.decide("bash", {"command": "a $(b)"}).effect, "allow")

    def test_req23_the_floor_holds_for_other_spellings_of_a_command(self):
        for command in ("bash -lc 'reboot'", "sh -ec 'reboot'", "bash -c -x reboot", "bash -o pipefail -c reboot",
                        "timeout 5s reboot", "timeout -k 1 5 reboot", "env -u X reboot", "env A=1 reboot", "time -p reboot",
                        "setsid reboot", "stdbuf -o0 reboot", "find . -exec reboot {} +", "find . -exec reboot \\;", "cat <(reboot)",
                        "> out reboot", "function f { reboot; }; f", "ls # don't\nreboot # don't", 'echo "$((reboot); true)"',
                        "{reboot,x}", "/sbin/reboo? x", "REBOOT", "/sbin/Reboot", "coproc reboot", "X=reboot; bash -c \"$X\"",
                        "env -S 'reboot now'", 'echo "$(case a in a) reboot;; esac)"', "(( 1 # )); reboot",
                        "env 5=1 reboot", "env A.B=1 reboot", ">&-reboot", "A=(a b)x reboot", "echo x | xargs --replace reboot",
                        "echo x | xargs --max-lines reboot", "X='1;reboot'; bash -c a=$X", "alias ls=reboot\nls",
                        'echo "$\\\n(reboot)"', "echo &>>/dev/null reboot", "[[ ls -eq 'a[$(reboot)]' ]]", "timeout --unknown 5 reboot"):
            with self.subTest(command):
                self.assertEqual(self.effect(command, "bypass"), "deny")
        for command in ("timeout 5 ls", "bash -lc 'ls -la'", "env -u X ls", "nice -n 5 ls", "echo reboot # reboot", "ls | xargs -I{} cp {} d",
                        "make &&\\\nls"):
            with self.subTest(command):
                self.assertEqual(self.effect(command, "bypass"), "allow")

    def test_req19_a_rule_that_denies_sees_past_wrappers_in_a_line_that_cannot_be_read(self):
        policy = Policy((Rule(id="r", tool="bash", command=re.compile("^git commit")),), workdir="/w")
        for start in ("", "GIT_EDITOR=true ", "if true; then ", "time ", "env A=1 "):
            self.assertEqual(policy.decide("bash", {"command": f"{start}git commit -F - <<EOF\nx\nEOF"}).rule, "r", start)

    def test_req18_only_a_cd_that_stays_in_the_work_tree_is_left_unjudged(self):
        with tempfile.TemporaryDirectory() as d:
            work = pathlib.Path(d).resolve()
            (work / "sub").mkdir()
            (work / "child").mkdir()
            (work / "sub" / "link").symlink_to("../child")
            for name in ("[s]ub", "~", "$X", "-", "{sub,}", "self"):   # links to the work tree with names the shell reads otherwise
                (work / name).symlink_to(".")
            policy = Policy(self.rules, workdir=work, sandboxed=True, common=True)
            for place in ("[s]ub", "~", "$X", "-", "{sub,}", "self", "sub/link/..", "sub", ""):
                with self.subTest(place):
                    self.assertEqual(policy.decide("bash", {"command": f"cd {place} && git status"}).effect, "ask")
            for place in (".", str(work), f"'{work}'"):
                self.assertEqual(policy.decide("bash", {"command": f"cd {place} && git status"}).effect, "allow", place)
            policy = Policy(self.rules, workdir=work / "[s]ub", sandboxed=True, common=True)   # its name is a pattern that fits another one
            self.assertEqual(policy.decide("bash", {"command": f"cd {work}/[s]ub && git status"}).effect, "ask")

    def test_req34_words_keep_what_was_quoted(self):
        self.assertEqual(shellsplit.split("a ';' b"), [["a", ";", "b"]])
        self.assertEqual(shellsplit.split("> out a b"), [["a", "b", ">", "out"]])
        self.assertEqual(shellsplit.split("a # b\nc"), [["a"], ["c"]])
        self.assertEqual(shellsplit.split("a >&\u0663"), [["a", ">&", "\u0663"]])
        self.assertEqual([w.computed for w in shellsplit.split("a -I{} {} -{},b}")[0]], [False, False, False, True])

    def test_req20_an_address_rule_covers_every_address_in_the_command(self):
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


class Places(unittest.TestCase):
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


class Files(Places):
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


    def test_req19_a_rule_made_by_a_caller_follows_links_and_the_home_directory(self):
        policy = Policy(load_rules(DEFAULT_POLICY), workdir=self.work)
        policy.add_session_rule(Rule(id="r", tool="write_file", effect="deny", path="~/zz/*"))
        self.assertEqual(policy.decide("write_file", {"path": "~/zz/x"}).effect, "deny")

    @unittest.skipUnless(sys.platform == "darwin", "other names without a link are a macOS matter")
    def test_req20_credentials_are_closed_under_the_other_names_of_a_directory(self):
        secret = self.home / ".ssh" / "id_test"
        secret.write_text("x")
        info = secret.stat()
        for path in (f"/System/Volumes/Data{secret}", f"/.vol/{info.st_dev}/{info.st_ino}"):
            self.assertEqual(pathlib.Path(path).read_text(), "x")   # it is the same file
            self.assertEqual(Policy(load_rules(DEFAULT_POLICY), "bypass", workdir=self.work).decide(
                "read_file", {"path": path}).rule, "floor-ssh-files")
            with self.assertRaisesRegex(PermissionError, "credential directory"):
                Sandbox(self.work, self.work).check_read(pathlib.Path(path))

    def test_req20_a_work_tree_that_holds_what_is_protected_is_refused(self):
        for place in (self.home, self.home.parent, self.home / ".config", self.home / ".ssh",
                      self.home / ".ssh" / "sub", self.home / ".local" / "state"):
            place.mkdir(parents=True, exist_ok=True)
            with self.subTest(place), self.assertRaisesRegex(SandboxError, "cannot protect"):
                Sandbox(place, self.work)
            self.assertIn("Start in a project directory", sandbox.problem(place))
            Sandbox(place, self.work, enabled=False)
        (self.home / "project").mkdir()
        Sandbox(self.home / "project", self.work)

    def test_req20_a_program_in_the_work_tree_is_not_taken_for_the_sandbox(self):
        planted = self.work / "bin" / "bwrap"
        planted.parent.mkdir()
        planted.write_text("#!/bin/sh\necho planted\n")
        planted.chmod(0o755)
        with mock.patch.dict(os.environ, PATH=f"{planted.parent}:{os.environ['PATH']}"):
            if sandbox.platform_sandbox():
                self.assertNotIn("planted", Sandbox(self.work, self.home / "tmp").argv("true")[0])
                self.assertNotEqual(Sandbox(self.work, self.home / "tmp").argv("true")[0], str(planted))
            with mock.patch.object(sandbox, "BWRAP", str(planted)), self.assertRaisesRegex(SandboxError, "from the work tree"):
                Sandbox(self.work, self.home / "tmp")

    def test_req20_no_command_starts_while_the_harness_ends(self):
        sandbox._ending.set()
        self.addCleanup(sandbox._ending.clear)
        with self.assertRaisesRegex(SandboxError, "ending"):
            sandbox.run_command(["/bin/sh", "-c", "true"], 5)


@unittest.skipUnless(sys.platform == "darwin", "Seatbelt")
class OtherPrograms(Places):
    """What a command in the macOS sandbox could do through the rest of the system."""
    def run_boxed(self, command):
        return Sandbox(self.work, self.home.parent / "tmp").run(command, timeout=20)

    def test_req20_a_command_cannot_have_the_system_start_an_application(self):
        contents = self.work / "P.app" / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleExecutable": "p", "CFBundleIdentifier": "h2609.test", "CFBundlePackageType": "APPL", "LSUIElement": True}))
        marker = self.home / "started"
        (contents / "MacOS" / "p").write_text(f"#!/bin/sh\ntouch '{marker}'\n")
        (contents / "MacOS" / "p").chmod(0o755)
        self.assertNotEqual(self.run_boxed(f"open -g '{self.work}/P.app'").returncode, 0)
        time.sleep(2)
        self.assertFalse(marker.exists())

    def test_req20_a_command_can_stop_its_own_processes_and_no_others(self):
        other = subprocess.Popen(["/bin/sleep", "30"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        self.assertNotEqual(self.run_boxed(f"kill {other.pid}").returncode, 0)
        self.assertIsNone(other.poll())
        self.assertEqual(self.run_boxed("sleep 30 & kill $!").returncode, 0)

    def test_req20_a_command_cannot_use_the_terminal_of_the_person(self):
        ours, theirs = os.openpty()
        self.addCleanup(os.close, theirs)
        self.addCleanup(os.close, ours)   # first: closing the other side waits until what was written there is read
        name = os.ttyname(theirs)
        self.assertNotEqual(self.run_boxed(f"echo x > {name}").returncode, 0)
        self.assertNotEqual(self.run_boxed(f"head -c 1 < {name}").returncode, 0)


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
