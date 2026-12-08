"""Confinement of tool calls: the operating system's sandbox for commands, a path check for file tools.

Commands run under Seatbelt (macOS, ``sandbox-exec``) or Bubblewrap (Linux, ``bwrap``),
using the system's own binaries. Inside the sandbox a command can read most of the file
system, write only to the work tree and one temporary directory, read no credential
directory, and use the network only when the caller says so. A read-only sandbox,
used in plan mode, leaves only the temporary directory writable.

The file tools run inside the harness process, so the operating system does not confine
them. They are held to the same write and read limits by a check on the resolved path.
"""
from __future__ import annotations

import atexit
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import tomllib
from dataclasses import dataclass

from .policy import real_path, same_file_text

LIMITS = tomllib.loads((pathlib.Path(__file__).parent / "sandbox_limits.toml").read_text(encoding="utf-8"))
CREDENTIALS, ENVIRONMENT = tuple(LIMITS["credentials"]), frozenset(LIMITS["environment"])
# The harness's own rules and logs: a work tree that holds them, or a credential path, is refused.
OWN = ("~/.config/h2609", "~/.local/state/h2609")
STARTERS = ("com.apple.coreservices.launchservicesd", "com.apple.lsd.open", "com.apple.lsd.openurl", "com.apple.coreservices.appleevents",
            "com.apple.coreservices.quarantine-resolver")
DEVICES = ("/dev/null", "/dev/tty", "/dev/stdout", "/dev/stderr", "/dev/dtracehelper")


class SandboxError(Exception):
    """The sandbox cannot be used on this system."""


def _bwrap() -> str | None:
    found = shutil.which("bwrap")
    return os.path.abspath(found) if found else None


# Looked up once, before any command has run: one could put another bwrap into a directory on PATH.
BWRAP = _bwrap()


def platform_sandbox() -> str | None:
    """Which sandbox this system offers: "seatbelt", "bubblewrap" or None."""
    if sys.platform == "darwin" and os.access("/usr/bin/sandbox-exec", os.X_OK):
        return "seatbelt"
    if sys.platform.startswith("linux") and BWRAP:
        return "bubblewrap"
    return None


def problem(workdir: pathlib.Path) -> str:
    """Why commands cannot run in a sandbox on this system; empty when they can. It runs one."""
    if platform_sandbox() is None:
        return "no sandbox on this system (sandbox-exec on macOS, bwrap on Linux). Install one"
    with tempfile.TemporaryDirectory(prefix="h2609-") as tmp:
        try:
            Sandbox(workdir, tmp)
        except SandboxError as error:
            return f"{error}. Start in a project directory"
        try:
            done = Sandbox(workdir, tmp).run("true", timeout=20)
        except (SandboxError, OSError, subprocess.TimeoutExpired) as error:
            return f"the sandbox does not start: {error}. Repair it"
    if done.returncode == 0:
        return ""
    return f"the sandbox does not start: {done.stderr.strip()[:300] or f'exit {done.returncode}'}. Repair it"


def environment(names=()) -> dict[str, str]:
    """The environment for a command: ordinary variables and the ones named."""
    return {k: v for k, v in os.environ.items() if k in ENVIRONMENT or k.startswith("LC_") or k in names}


_running: set[int] = set()   # the process groups of commands that have not ended
_ending = threading.Event()


@atexit.register
def stop_commands() -> None:
    """The harness is ending. A command in an editor session runs in a thread that nobody waits for."""
    _ending.set()
    for group in list(_running):
        _kill(group)


def _kill(group: int) -> None:
    try:
        os.killpg(group, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):   # nothing is left; macOS says the second
        pass


def run_command(argv: list[str], timeout: float, **options) -> subprocess.CompletedProcess:
    """Run a command to its end. When this returns or raises, its process group has been stopped.

    It gets no standard input: the harness's own may be the protocol stream of an editor.
    """
    if _ending.is_set():
        raise SandboxError("the harness is ending")
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", start_new_session=True, **options)
    _running.add(process.pid)
    try:
        out, err = process.communicate(timeout=timeout)
        return subprocess.CompletedProcess(argv, process.returncode, out, err)
    finally:
        _kill(process.pid)
        _running.discard(process.pid)
        process.wait()
        process.stdout.close()
        process.stderr.close()


def local_sockets() -> list[str]:
    """The sockets in the file system that a program on this Linux system is listening on now."""
    try:
        lines = pathlib.Path("/proc/net/unix").read_text(errors="replace").splitlines()[1:]
    except OSError:
        return []
    paths = {os.path.realpath(fields[7]) for fields in (line.split(None, 7) for line in lines)
             if len(fields) == 8 and fields[7].startswith("/")}
    return sorted(p for p in paths if os.path.exists(p) and not os.path.isdir(p))


def _same(path: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(same_file_text(str(path)))


def _inside(path: pathlib.Path, parent: pathlib.Path) -> bool:
    return path == parent or parent in path.parents


@dataclass
class Sandbox:
    workdir: pathlib.Path
    tmpdir: pathlib.Path
    enabled: bool = True
    read_only: bool = False   # the work tree cannot be written
    pass_env: tuple[str, ...] = ()   # variables commands get besides the ordinary ones

    def __post_init__(self):
        self.workdir = real_path(self.workdir)
        self.tmpdir = real_path(self.tmpdir)
        self.writable = [self.tmpdir] if self.read_only else [self.workdir, self.tmpdir]
        self.credentials = [real_path(os.path.expanduser(c)) for c in CREDENTIALS]
        self.own = [real_path(os.path.expanduser(c)) for c in OWN]
        if self.enabled:
            for path in (*self.credentials, *self.own):
                if _inside(_same(path), _same(self.workdir)) or _inside(_same(self.workdir), _same(path)):
                    raise SandboxError(f"the sandbox cannot protect {path} when the work tree is {self.workdir}")
            if BWRAP and any(_inside(pathlib.Path(p), self.workdir) for p in (BWRAP, os.path.realpath(BWRAP))):
                raise SandboxError(f"bwrap is taken from the work tree: {BWRAP}")
        for path in (self.workdir, self.tmpdir, *self.credentials):
            if '"' in str(path) or "\n" in str(path):
                raise SandboxError(f"path cannot be written into a sandbox profile: {path!r}")

    # ---- file tools: a check in the harness process -------------------------------

    def check_write(self, path: pathlib.Path) -> None:
        self.check_read(path)
        resolved = real_path(path)
        if self.enabled and not any(_inside(resolved, w) for w in self.writable):
            raise PermissionError(f"sandbox: writes are limited to {' and '.join(map(str, self.writable))}; "
                                  f"{resolved} is outside")

    def check_read(self, path: pathlib.Path) -> None:
        """Holds without the sandbox too: it needs nothing from the operating system."""
        resolved = real_path(path)
        if any(_inside(_same(resolved), _same(c)) for c in self.credentials):
            raise PermissionError(f"{resolved} is in a credential directory or the harness's own answers and logs")

    # ---- commands: the operating system's sandbox ---------------------------------

    def profile(self, network: bool) -> str:
        """The Seatbelt profile. Later rules win over earlier ones."""
        lines = ["(version 1)", "(allow default)", "(deny file-write*)",
                 "(allow file-write* " + " ".join(f'(subpath "{w}")' for w in self.writable),
                 "  " + " ".join(f'(literal "{d}")' for d in DEVICES),
                 '  (regex #"^/dev/fd/"))',
                 # The user's terminals, the one with the permission question among them.
                 '(deny file-read* file-write* (regex #"^/dev/ttys[0-9]+$"))',
                 # Other processes, and the system services that would start a program outside the sandbox.
                 "(deny signal)", "(allow signal (target same-sandbox))",
                 "(deny lsopen)", "(deny appleevent-send)", "(deny job-creation)",
                 "(deny mach-lookup " + " ".join(f'(global-name "{s}")' for s in STARTERS) + ")"]
        lines += [f'(deny file-read* (subpath "{c}"))' for c in self.credentials]
        if not network:
            lines.append("(deny network*)")
        return "\n".join(lines)

    def argv(self, command: str, network: bool = False) -> list[str]:
        kind = platform_sandbox()
        if kind == "seatbelt":
            return ["/usr/bin/sandbox-exec", "-p", self.profile(network), "/bin/bash", "-c", command]
        if kind == "bubblewrap":
            argv = [BWRAP, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--cap-drop", "ALL"]
            for directory in self.writable:
                argv += ["--bind", str(directory), str(directory)]
            for credential in self.credentials:
                if credential.is_dir():
                    argv += ["--tmpfs", str(credential)]
                elif credential.exists():
                    argv += ["--ro-bind", "/dev/null", str(credential)]
            if not network:
                argv.append("--unshare-net")
                for path in local_sockets():   # they are files, so the line above does not close them
                    argv += ["--ro-bind", "/dev/null", path]
            return argv + ["--unshare-pid", "--die-with-parent", "--chdir", str(self.workdir), "/bin/bash", "-c", command]
        raise SandboxError("no sandbox on this system: sandbox-exec (macOS) or bwrap (Linux) is needed")

    def run(self, command: str, network: bool = False, timeout: float = 120) -> subprocess.CompletedProcess:
        argv = self.argv(command, network) if self.enabled else ["/bin/sh", "-c", command]
        return run_command(argv, timeout, cwd=self.workdir,
                           env={**environment(self.pass_env), "TMPDIR": str(self.tmpdir)})
