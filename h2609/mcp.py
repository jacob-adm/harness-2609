"""A client for Model Context Protocol servers over standard input and output.

Servers are listed in the user's configuration directory only: a file in a repository
cannot start a process. Each server's tools become harness tools named
``mcp__<server>__<tool>``, so they pass through deferred loading, the policy and the
action log like any other tool. A server process is started by the harness and is not
inside the sandbox.

Implemented: initialize, tools/list (with paging) and tools/call, protocol version
2025-06-18. Not implemented: other transports, resources, prompts, sampling,
elicitation, authorisation.
"""
from __future__ import annotations

import json
import os
import pathlib
import queue
import re
import subprocess
import threading

from .tools import Tool

PROTOCOL = "2025-06-18"
ACCEPTED = {"2025-06-18", "2025-03-26", "2024-11-05"}
TIMEOUT = 60
INSTRUCTIONS_LIMIT = 2000
_NAME = re.compile(r"[^A-Za-z0-9_-]")


class McpError(Exception):
    """A server could not be started, or broke the protocol, or answered with an error."""


class Server:
    def __init__(self, name: str, command: list[str], env: dict | None = None, timeout: float = TIMEOUT):
        self.name, self.timeout, self._next, self.instructions = name, timeout, 0, ""
        self._one_at_a_time = threading.Lock()   # editor sessions share a server
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                            env={**os.environ, **(env or {})})
        except OSError as error:
            raise McpError(f"{name}: cannot start {command[0]}: {error}") from error
        self._lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            answer = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                                 "clientInfo": {"name": "h2609", "version": "0"}})
            if answer.get("protocolVersion") not in ACCEPTED:
                raise McpError(f"{name}: unsupported protocol version {answer.get('protocolVersion')!r}")
            self.instructions = str(answer.get("instructions") or "")[:INSTRUCTIONS_LIMIT]
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except BaseException:   # the harness may be ending
            self.close()
            raise

    def _read(self) -> None:
        for line in self.process.stdout:
            self._lines.put(line)
        self._lines.put(None)   # the server closed its output

    def _send(self, message: dict) -> None:
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError) as error:
            raise McpError(f"{self.name}: the server is not running") from error

    def request(self, method: str, params: dict) -> dict:
        with self._one_at_a_time:
            return self._exchange(method, params)

    def _exchange(self, method: str, params: dict) -> dict:
        self._next += 1
        wanted = self._next
        self._send({"jsonrpc": "2.0", "id": wanted, "method": method, "params": params})
        while True:
            try:
                line = self._lines.get(timeout=self.timeout)
            except queue.Empty:
                raise McpError(f"{self.name}: no answer to {method} in {self.timeout:g} seconds") from None
            if line is None:
                raise McpError(f"{self.name}: the server stopped before answering {method}")
            try:
                message = json.loads(line)
            except ValueError:
                continue   # not protocol output; some servers print banners
            if not isinstance(message, dict):
                continue
            if "method" in message:
                if "id" in message:   # a request from the server: nothing it can ask for is supported
                    self._send({"jsonrpc": "2.0", "id": message["id"],
                                "error": {"code": -32601, "message": "not supported by this client"}})
                continue
            if message.get("id") != wanted:
                continue
            if "error" in message:
                raise McpError(f"{self.name}: {method}: {message['error'].get('message', message['error'])}")
            return message.get("result") or {}

    def list_tools(self) -> list[dict]:
        tools, cursor = [], None
        while True:
            page = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools += page.get("tools", [])
            cursor = page.get("nextCursor")
            if not cursor:
                return tools

    def call(self, tool: str, arguments: dict) -> str:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        parts = [block.get("text", "") if block.get("type") == "text" else f"[{block.get('type')} content not shown]"
                 for block in result.get("content", [])]
        output = "\n".join(parts)
        if result.get("isError"):
            raise McpError(f"{self.name}: {tool}: {output}")
        return output

    def close(self) -> None:
        try:
            self.process.stdin.close()
            self.process.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait()
        if self.process.stdout:
            self.process.stdout.close()


def _caller(server: Server, tool: str):
    """A function that calls this one tool, whatever names the model gives its arguments."""
    return lambda **arguments: server.call(tool, arguments)


def tools_of(server: Server) -> dict[str, Tool]:
    """A server's tools as harness tools. The server's own schema is passed to the model as it is."""
    out = {}
    for spec in server.list_tools():
        name = f"mcp__{_NAME.sub('_', server.name)}__{_NAME.sub('_', spec['name'])}"[:64]
        if name in out:   # a rule or an answer for one would cover the other
            raise McpError(f"two of its tools would both be named {name}")
        schema = spec.get("inputSchema") or {"type": "object", "properties": {}}
        out[name] = Tool(name, str(spec.get("description") or "")[:1000], {}, [],
                         _caller(server, spec["name"]), input_schema=schema)
    return out


def wrong_entry(entry) -> str:
    """What is wrong with a server's entry in the configuration file, or an empty string."""
    if not isinstance(entry, dict):
        return "its entry is not an object"
    command, env, timeout = entry.get("command"), entry.get("env") or {}, entry.get("timeout", TIMEOUT)
    if not isinstance(command, list) or not command or not all(isinstance(word, str) for word in command):
        return "command must be a list of words"
    if not isinstance(env, dict) or not all(isinstance(value, str) for value in env.values()):
        return "env must be an object whose values are text"
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        return "timeout must be a number of seconds"
    return ""


def connect(config: pathlib.Path, warn=lambda message: None) -> tuple[list[Server], dict[str, Tool]]:
    """Start every server in the configuration file. A server that fails is reported and left out."""
    if config is None or not pathlib.Path(config).is_file():
        return [], {}
    try:
        data = json.loads(pathlib.Path(config).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise McpError(f"{config}: not a server list: {error}") from error
    entries = data.get("servers", {}) if isinstance(data, dict) else None
    if not isinstance(entries, dict):
        raise McpError(f"{config}: servers must be an object with one entry for each server")
    servers, tools = [], {}
    for name, entry in entries.items():
        fault = wrong_entry(entry)
        if fault:
            warn(f"MCP server {name} was left out: {fault}")
            continue
        server = None
        try:
            server = Server(name, entry["command"], entry.get("env"), entry.get("timeout", TIMEOUT))
            offered = tools_of(server)
            if set(offered) & set(tools):
                raise McpError(f"another server already has a tool named {sorted(set(offered) & set(tools))[0]}")
            tools.update(offered)
            servers.append(server)
        except Exception as error:   # whatever one server sends, the others are still used
            warn(f"MCP server {name} was left out: {type(error).__name__}: {error}")
            if server is not None:
                server.close()
        except BaseException:
            for one in {*servers, *([server] if server else [])}:
                one.close()
            raise
    return servers, tools


def prompt_section(servers: list[Server]) -> str:
    """What connected servers say about themselves. It comes from the server, so it is marked as such."""
    noted = [s for s in servers if s.instructions.strip()]
    if not noted:
        return ""
    return "\n".join(f'<mcp-server name="{s.name}">\n{s.instructions.strip()}\n</mcp-server>' for s in noted)
