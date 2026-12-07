"""Symbol questions over real code, answered with text search; ast gives the right answers."""
import ast, asyncio, email, json, pathlib, re, shutil, sys, tempfile, time
from h2609.cli import build_agent
from h2609.openai_provider import OpenAICompatibleModel

INFO = {"provider": "openai-compatible", "base_url": "http://localhost:11434/v1",
        "context_window": 32000, "max_tokens": 6000}
TASKS = [("defs", asyncio, "cancel"), ("defs", asyncio, "is_closing"), ("defs", email, "fold"),
         ("callers", asyncio, "_maybe_pause_protocol"), ("callers", asyncio, "_set_state"),
         ("callers", email, "is_multipart")]

def truth(kind, root, name):
    out = set()
    for p in sorted(root.rglob("*.py")):
        rel = str(p.relative_to(root))
        def walk(node, q):
            for c in ast.iter_child_nodes(node):
                q2 = q
                if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    q2 = q + [c.name]
                    if kind == "defs" and c.name == name and not isinstance(c, ast.ClassDef):
                        out.add((rel, str(c.lineno)))
                if kind == "callers" and isinstance(c, ast.Call):
                    f = c.func
                    if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)) == name:
                        out.add((rel, ".".join(q) or "<module>"))
                walk(c, q2)
        walk(ast.parse(p.read_text()), [])
    return out

def question(kind, name):
    if kind == "defs":
        return (f"Find every function or method named exactly `{name}` that is defined in the Python files here, in all "
                "subdirectories. Change nothing. End with one line per definition in the form\nANSWER path:line\n"
                "where path is relative to the working directory and line is the line of the def keyword.")
    return (f"Find every function or method in the Python files here, in all subdirectories, whose body calls `{name}` "
            "(as a function or a method). Change nothing. End with one line per calling function, each listed once, in "
            "the form\nANSWER path qualified_name\nwhere path is relative to the working directory and qualified_name "
            "is Class.method for a method, function for a function, outer.inner for a nested one, and <module> for "
            "code outside any function.")

def parse(kind, text):
    pat = r"ANSWER\s+`?([\w./-]+\.py):(\d+)" if kind == "defs" else r"ANSWER\s+`?([\w./-]+\.py)`?\s+`?([\w.<>]+)"
    return {(p.removeprefix("./"), x) for p, x in re.findall(pat, text)}

if __name__ == "__main__":
    out = open(sys.argv[2], "a")
    for n in range(int(sys.argv[1])):
        for kind, pkg, name in TASKS:
            d = pathlib.Path(tempfile.mkdtemp(prefix="sym-")).resolve()
            shutil.copytree(pathlib.Path(pkg.__file__).parent, d, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
            want = truth(kind, d, name)
            agent = build_agent(OpenAICompatibleModel("gpt-oss:20b", INFO), d, max_turns=25, mode="bypass", max_seconds=400)
            t = time.time()
            try:
                r = agent.run(question(kind, name)); status, answer, why = r.status, r.text, r.reason
            except Exception as error:
                status, answer, why = "exception", "", repr(error)[:300]
            got = parse(kind, answer)
            calls = [b.get("input") for m in agent.messages if m["role"] == "assistant" and isinstance(m["content"], list)
                     for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
            out.write(json.dumps({"round": n, "kind": kind, "pkg": pkg.__name__, "name": name, "status": status,
                "reason": why, "want": sorted(want), "got": sorted(got), "missed": sorted(want - got),
                "wrong": sorted(got - want), "calls": calls, "answer": answer}) + "\n"); out.flush()
            print(n, kind, name, status, "want", len(want), "got", len(got), "missed", len(want - got),
                  "wrong", len(got - want), round(time.time() - t), flush=True)
