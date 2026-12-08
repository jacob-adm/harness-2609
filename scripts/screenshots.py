#!/usr/bin/env python3
"""Render terminal pictures (SVG) of real runs of h2609 to docs/screenshots.

The command line, the questions, the sandbox, the edit, the check and the log are real. The model is not: a
local server gives scripted answers, so the pictures need no key and no network. Keys are typed into a
pseudo-terminal. The temporary home directory is shown as /home/demo, and nothing else is changed.

    python3 scripts/screenshots.py
"""
import getpass
import http.server
import json
import os
import pathlib
import pty
import select
import subprocess
import sys
import tempfile
import threading
import time
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
TASK = "The test in test_calc.py fails. Fix the bug."
CHECK = "python3 -m unittest -q"


def call(name, **arguments):
    return {"content": None, "tool_calls": [{"id": "c", "type": "function", "function": {
        "name": name, "arguments": json.dumps(arguments)}}]}


SCRIPT = [
    call("bash", command=CHECK),
    call("read_file", path="calc.py"),
    call("search_replace", path="calc.py", search="return a - b", replace="return a + b"),
    {"content": "add() subtracted its second argument. It now adds, and the test passes."},
]


class Model(http.server.BaseHTTPRequestHandler):
    left: list = []

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = json.dumps({"choices": [{"message": self.left.pop(0), "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 1200, "completion_tokens": 60}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def on_a_terminal(command, cwd, env, keys):
    """Run a command on a pseudo-terminal. ``keys`` are typed one after the other, each when a question ends with ': '."""
    ours, theirs = pty.openpty()
    process = subprocess.Popen(command, cwd=cwd, env=env, stdin=theirs, stdout=theirs, stderr=theirs, start_new_session=True)
    os.close(theirs)
    shown, keys, answered, end = b"", list(keys), 0, time.time() + 60
    while time.time() < end:
        if select.select([ours], [], [], 0.2)[0]:
            try:
                data = os.read(ours, 65536)
            except OSError:
                break
            if not data:
                break
            shown += data
        elif process.poll() is not None:
            break
        if keys and shown.count(b"Allow?") > answered and shown.endswith(b": "):
            answered += 1
            os.write(ours, keys.pop(0).encode() + b"\n")
    os.close(ours)
    if keys:
        raise SystemExit(f"not asked as often as expected; left: {keys}\n{shown.decode()}")
    return shown.decode().replace("\r\n", "\n"), process.wait(timeout=10)


CHAR_W, LINE_H, PAD, BAR, MAX_COLS = 8.4, 20, 18, 34, 112
COLOURS = {"bg": "#0d1117", "bar": "#161b22", "fg": "#e6edf3", "prompt": "#7ee787", "dim": "#8b949e", "border": "#30363d"}


def render(title, steps):
    """One picture of several commands: ``steps`` are (command, output, exit status)."""
    raw = []
    for command, output, status in steps:
        raw.append(("prompt", "$ " + command))
        raw += [("fg", line.expandtabs(8)) for line in output.strip("\n").split("\n")]
        raw.append(("dim", f"# exit status {status}"))
    lines = [(kind, text[i:i + MAX_COLS]) for kind, text in raw for i in range(0, len(text) or 1, MAX_COLS)]
    width = round(max(len(text) for _, text in lines) * CHAR_W + 2 * PAD)
    height = BAR + PAD + len(lines) * LINE_H + PAD // 2
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
           f'role="img" aria-label="{escape(title)}">', f"<title>{escape(title)}</title>",
           f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="8" fill="{COLOURS["bg"]}" stroke="{COLOURS["border"]}"/>',
           f'<path d="M0.5 {BAR}V8.5a8 8 0 0 1 8-8h{width - 17}a8 8 0 0 1 8 8V{BAR}z" fill="{COLOURS["bar"]}"/>']
    out += [f'<circle cx="{PAD + i * 20}" cy="{BAR // 2}" r="6" fill="{colour}"/>'
            for i, colour in enumerate(("#ff5f57", "#febc2e", "#28c840"))]
    out.append(f'<text x="{width / 2}" y="{BAR // 2 + 4}" text-anchor="middle" fill="{COLOURS["dim"]}" '
               f'font-family="ui-sans-serif, system-ui, sans-serif" font-size="12">{escape(title)}</text>')
    out.append('<g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="14">')
    for n, (kind, text) in enumerate(lines):   # spaces that an image viewer does not collapse
        shown = escape(text).replace(" ", " ")
        out.append(f'<text x="{PAD}" y="{BAR + PAD + n * LINE_H + 10}" fill="{COLOURS[kind]}">{shown}</text>')
    return "\n".join([*out, "</g></svg>"]) + "\n"


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Model.left = list(SCRIPT)
    with tempfile.TemporaryDirectory() as directory:
        home = pathlib.Path(directory).resolve()
        work, own = home / "calc", home / ".config" / "h2609"
        work.mkdir()
        own.mkdir(parents=True)
        (work / "calc.py").write_text("def add(a, b):\n    return a - b\n")
        (work / "test_calc.py").write_text("import unittest\nfrom calc import add\n\n\nclass Add(unittest.TestCase):\n"
                                           "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")
        for file in work.iterdir():   # Python takes a file changed in the same second, with the same size, for unchanged
            os.utime(file, (time.time() - 3600,) * 2)
        (own / "models.json").write_text(json.dumps({"models": {"demo": {
            "provider": "openai-compatible", "base_url": f"http://127.0.0.1:{server.server_port}/v1",
            "context_window": 32000, "max_tokens": 4000}}}))
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT), "TERM": "dumb", "LANG": "en_US.UTF-8",
               "PYTHONDONTWRITEBYTECODE": "1"}
        h2609 = [sys.executable, "-m", "h2609.cli"]

        def step(shown, *arguments, keys=()):
            output, status = on_a_terminal([*h2609, *arguments], work, env, keys)
            output = output.replace(str(home), "/home/demo")
            for private in (str(pathlib.Path.home()), getpass.getuser(), directory):
                if private in output:
                    raise SystemExit(f"{shown}: the output contains {private}")
            print(f"$ {shown}\n{output}# exit status {status}\n")
            return shown, output, status
        run = step(f'h2609 --model demo --check "{CHECK}" "{TASK}"', "--model", "demo", "--check", CHECK, TASK, keys=("p", "y"))
        log = next((home / ".local" / "state" / "h2609" / "runs").glob("*.jsonl"))
        kept = step("h2609 --answers-list", "--answers-list")
        verified = step(f"h2609 --verify-log ~/{log.relative_to(home)}", "--verify-log", str(log))
    if [run[2], kept[2], verified[2]] != [0, 0, 0]:
        raise SystemExit("a command failed")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "run.svg").write_text(render("h2609 asks, fixes a bug and runs the check", [run]), encoding="utf-8")
    (OUT / "after.svg").write_text(render("the kept answer and the log of the run", [kept, verified]), encoding="utf-8")


if __name__ == "__main__":
    main()
