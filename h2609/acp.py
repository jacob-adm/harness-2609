"""The harness as an Agent Client Protocol server over standard input and output.

An editor or another host starts ``h2609 --acp``, opens a session for a directory and
sends prompts. The server reports the answer text and every tool call as it happens, and
asks the client for permission wherever the policy would ask a person.

Implemented: initialize, session/new, session/prompt, session/cancel (protocol version 1).
The only messages this server originates are the two in ``OUTBOUND``. Not implemented:
loading a saved session, modes over the protocol, the client's file-system and terminal
methods, authentication. MCP servers named by the client are ignored: servers come from
the user's configuration directory only.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import threading
import uuid

from . import question
from .policies import StopRun

VERSION = 1
OUTBOUND = ("session/update", "session/request_permission")
KINDS = {"bash": "execute", "read_file": "read", "write_file": "edit", "search_replace": "edit",
         "tool_search": "search", "load_skill": "read"}
OPTIONS = [{"optionId": "yes", "name": "Allow", "kind": "allow_once"},
           {"optionId": "always", "name": "Allow for this session", "kind": "allow_always"},
           {"optionId": "no", "name": "Reject", "kind": "reject_once"}]
KEPT = [{"optionId": "project", "name": "Always allow this exact command in this project", "kind": "allow_always"},
        {"optionId": "never", "name": "Never allow this exact command in this project", "kind": "reject_always"}]
SHOWN = 4000
TITLE = 200


def content(text: str) -> dict:
    return {"type": "content", "content": {"type": "text", "text": text}}


def block(text: str) -> str:
    """The text as a Markdown code block that nothing inside it can close."""
    fence = "`" * max(3, 1 + max(map(len, re.findall("`+", text)), default=0))
    return f"{fence}\n{text}\n{fence}"


class Cancel:
    """A policy that stops the run once the client has cancelled the prompt."""

    def __init__(self):
        self.requested = False

    def new_task(self) -> None:
        self.requested = False

    def before_turn(self, agent) -> None:
        if self.requested:
            raise StopRun("cancelled")


class Session:
    def __init__(self, server: "AcpServer", session_id: str, cwd: pathlib.Path):
        self.server, self.id, self.cancel, self.current_call = server, session_id, Cancel(), None
        self.agent = server.make_agent(cwd, self.ask, self.ask_continue)
        self.agent.policies.insert(0, self.cancel)
        self.agent.observer = self.observe

    def update(self, **update) -> None:
        self.server.notify("session/update", {"sessionId": self.id, "update": update})

    def observe(self, event: str, details: dict) -> None:
        if event == "message":
            self.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": details["text"]})
        elif event == "tool_call":
            shown = details["args"].get("command") or details["args"].get("path") or "" \
                if isinstance(details["args"], dict) else ""
            title = question.visible(f"{details['name']}: {shown}" if shown else details["name"])
            title = title if len(title) <= TITLE else title[:TITLE] + " …"
            self.current_call = {**details, "title": title}
            self.update(sessionUpdate="tool_call", toolCallId=details["id"], status="pending", title=title,
                        kind=KINDS.get(details["name"], "other"), rawInput=details["args"])
        elif event == "tool_result":
            made = [] if details["failed"] else (self.current_call or {}).get("diff", [])
            self.update(sessionUpdate="tool_call_update", toolCallId=details["id"],
                        status="failed" if details["failed"] else "completed",
                        content=[*made, content(details["output"][:SHOWN])])

    def ask(self, tool: str, args: dict) -> str:
        """The policy has no rule for this call: ask the client. No answer, or a cancelled one, is a no."""
        call = self.current_call or {"id": "unknown", "title": tool}
        change, shown = question.describe(tool, args, self.agent.tools)
        if change is not None:
            call["diff"] = [{"type": "diff", "path": str(change.path), "oldText": change.before, "newText": change.after}]
        answer = self.server.request("session/request_permission", {
            "sessionId": self.id,
            "options": [OPTIONS[0], {**OPTIONS[1], "name": f"Allow {question.scope(tool)} for this session"}, OPTIONS[2],
                        *(KEPT if tool == "bash" else [])],
            "toolCall": {"toolCallId": call["id"], "title": call["title"], "rawInput": args, "status": "pending",
                         "content": call["diff"] if change is not None else [
                             content(block(shown)), *([content(question.KEPT)] if tool == "bash" else [])]}})
        return self.chosen(answer)

    def ask_continue(self) -> bool:
        call = self.current_call or {"id": "unknown"}
        answer = self.server.request("session/request_permission", {
            "sessionId": self.id, "options": [OPTIONS[0], OPTIONS[2]],
            "toolCall": {"toolCallId": call["id"],
                         "title": "The model has made the same tool call three times in a row. Let it continue?"}})
        if self.cancel.requested or ((answer or {}).get("outcome") or {}).get("outcome") == "cancelled":
            raise StopRun("cancelled")
        return self.chosen(answer) == "yes"

    @staticmethod
    def chosen(answer: dict | None) -> str:
        outcome = (answer or {}).get("outcome") or {}
        chosen = outcome.get("optionId") if outcome.get("outcome") == "selected" else None
        return chosen if chosen in ("yes", "always", "project", "never") else "no"

    def prompt(self, blocks: list) -> dict:
        parts = [b.get("text", "") if b.get("type") == "text"
                 else f"[{b.get('type')}: {b.get('uri') or b.get('name') or 'not shown'}]" for b in blocks or []]
        result = self.agent.run("\n".join(p for p in parts if p), keep=True)
        if result.status == "error":
            raise RuntimeError(result.reason)
        if result.status == "stopped" and result.reason != "cancelled":
            self.update(sessionUpdate="agent_message_chunk",
                        content={"type": "text", "text": f"[stopped: {result.reason}]"})
        if result.status == "refused":
            return {"stopReason": "refusal"}
        if result.status == "stopped":
            return {"stopReason": "cancelled" if result.reason == "cancelled" else "max_turn_requests"}
        return {"stopReason": "end_turn"}


class AcpServer:
    """``make_agent(cwd, ask, ask_continue)`` builds the agent for a new session."""

    def __init__(self, make_agent, reader=None, writer=None):
        self.make_agent = make_agent
        self.reader, self.writer = reader or sys.stdin, writer or sys.stdout
        self.sessions: dict[str, Session] = {}
        self._write_lock, self._next = threading.Lock(), 0
        self._waiting: dict[int, tuple[threading.Event, list]] = {}

    def _send(self, message: dict) -> None:
        with self._write_lock:
            self.writer.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
            self.writer.flush()

    def notify(self, method: str, params: dict) -> None:
        assert method in OUTBOUND
        self._send({"method": method, "params": params})

    def request(self, method: str, params: dict, timeout: float = 600) -> dict | None:
        """Ask the client something and wait for its answer. None when it does not answer."""
        assert method in OUTBOUND
        with self._write_lock:
            self._next += 1
            number = self._next
        done, box = threading.Event(), []
        self._waiting[number] = (done, box)
        self._send({"id": number, "method": method, "params": params})
        done.wait(timeout)
        self._waiting.pop(number, None)
        return box[0] if box else None

    def _answer(self, message: dict, handler) -> None:
        try:
            self._send({"id": message["id"], "result": handler(message.get("params") or {})})
        except KeyError as error:
            self._send({"id": message["id"], "error": {"code": -32602, "message": f"invalid params: {error}"}})
        except Exception as error:   # the client is told; the server keeps running
            self._send({"id": message["id"], "error": {"code": -32603, "message": f"{type(error).__name__}: {error}"}})

    def initialize(self, params: dict) -> dict:
        return {"protocolVersion": VERSION,
                "agentCapabilities": {"loadSession": False},
                "agentInfo": {"name": "h2609", "version": "0"}, "authMethods": []}

    def new_session(self, params: dict) -> dict:
        cwd = pathlib.Path(params["cwd"])
        if not cwd.is_absolute() or not cwd.is_dir():
            raise KeyError(f"cwd must be an existing absolute directory: {cwd}")
        session_id = uuid.uuid4().hex
        self.sessions[session_id] = Session(self, session_id, cwd)
        return {"sessionId": session_id}

    def prompt(self, params: dict) -> dict:
        return self.sessions[params["sessionId"]].prompt(params["prompt"])

    def serve(self) -> None:
        handlers = {"initialize": self.initialize, "session/new": self.new_session}
        workers = []
        for line in self.reader:
            try:
                message = json.loads(line)
            except ValueError:
                self._send({"id": None, "error": {"code": -32700, "message": "parse error"}})
                continue
            method = message.get("method")
            if method is None:                       # an answer to a request this server made
                waiting = self._waiting.get(message.get("id"))
                if waiting:
                    waiting[1].append(message.get("result"))
                    waiting[0].set()
            elif method == "session/cancel":         # a notification: stop before the next model call
                session = self.sessions.get((message.get("params") or {}).get("sessionId"))
                if session:
                    session.cancel.requested = True
            elif method == "session/prompt":         # runs beside the reader, which must keep reading
                worker = threading.Thread(target=self._answer, args=(message, self.prompt), daemon=True)
                workers.append(worker)
                worker.start()
            elif "id" in message:
                if method in handlers:
                    self._answer(message, handlers[method])
                else:
                    self._send({"id": message["id"], "error": {"code": -32601, "message": f"method not found: {method}"}})
        for waiting in list(self._waiting.values()):   # the client went away: nobody will answer
            waiting[0].set()
        for worker in workers:
            worker.join(timeout=5)
