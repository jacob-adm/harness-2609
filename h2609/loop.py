"""The agent loop: call the model, run the tool calls it returns in order, repeat."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Callable

from .compaction import estimate_tokens
from .context import ContextFiles
from .policies import Policy, StopRun
from .provider import ContextOverflow, MalformedResponse, Model, ProviderError, Response, text
from .tools import Tool, exit_status, truncate
from .untrusted import wrap

TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


@dataclass
class Result:
    status: str  # "answered", "stopped", "refused" or "error"
    text: str = ""
    reason: str = ""
    turns: int = 0
    cost: float = 0.0
    checked: bool | None = None  # the finish check passed (True), or none was configured (None)


def malformed(tool: Tool | None, args) -> str:
    """Why a tool call is not well formed, or an empty string."""
    if tool is None:
        return "no such tool"
    if not isinstance(args, dict):
        return "arguments are not an object"
    schema = tool.schema["input_schema"]
    properties = schema.get("properties", {})
    missing = [name for name in schema.get("required", []) if name not in args]
    unknown = [name for name in args if name not in properties] if schema.get("additionalProperties") is False else []
    def kind(name):
        declared = properties[name].get("type") if isinstance(properties[name], dict) else None
        return TYPES.get(declared, object) if isinstance(declared, str) else object
    wrong = [name for name, value in args.items() if name in properties and not isinstance(value, kind(name))]
    if missing or unknown or wrong:
        return "; ".join(f"{label}: {', '.join(names)}" for label, names in
                         (("missing", missing), ("unknown", unknown), ("wrong type", wrong)) if names)
    return ""


@dataclass
class Agent:
    model: Model
    tools: dict[str, Tool]
    system: str
    policies: list[Policy] = field(default_factory=list)
    context: ContextFiles | None = None
    compaction: object | None = None  # reused when the provider reports an overflow
    gate: Callable[[str, dict], object] | None = None  # asked before every tool call
    log: object | None = None  # records every decision and every result
    finish_check: Callable[[], tuple[bool, str]] | None = None  # run by the harness after a final answer
    observer: Callable[[str, dict], None] | None = None  # told about answers and tool calls as they happen
    messages: list[dict] = field(default_factory=list)
    task: dict | None = None   # the message that holds the current task
    turns: int = 0
    cost: float = 0.0
    context_tokens: int = 0
    # Facts the loop counts and policies act on.
    malformed_streak: int = 0   # consecutive responses that were malformed, empty or cut off
    repeat_streak: int = 0      # consecutive turns that made exactly the same tool calls
    _last_calls: str = ""

    def run(self, task: str, keep: bool = False) -> Result:
        """Run one task. With ``keep``, the task continues the conversation already held."""
        self.task = {"role": "user", "content": [text(task)]}
        held = self.messages if keep else []
        if held and any(b.get("type") == "tool_use" for b in held[-1]["content"]):
            held = held[:-1]   # calls that never got a result: providers reject the conversation
        self.messages = [*held, self.task]
        self.turns = self.malformed_streak = self.repeat_streak = 0
        self.cost = 0.0
        self._last_calls = ""
        for policy in self.policies:   # caps count per task
            if hasattr(policy, "new_task"):
                policy.new_task()
        self.context_tokens = estimate_tokens(self.system, self.messages)
        try:
            while True:
                for policy in self.policies:
                    policy.before_turn(self)
                # Read every turn: a search may have added tools since the last request.
                try:
                    response = self._complete([t.schema for t in self.tools.values()])
                except MalformedResponse as error:
                    self.turns += 1
                    self.malformed_streak += 1
                    self.messages.append({"role": "user", "content": [text(
                        "Your last tool call was not run: it was not valid JSON. Send it again with valid "
                        "JSON arguments. The model server's message follows.\n"
                        + wrap(truncate(str(error), 4000), "model-server"))]})
                    continue
                self.turns += 1
                self.cost += response.cost
                self.context_tokens = (response.input_tokens + response.output_tokens
                                       or estimate_tokens(self.system, self.messages))
                said = [b for b in response.content if b.get("type") != "text" or b["text"].strip()]
                if said:   # providers reject an empty message
                    self.messages.append({"role": "assistant", "content": said})
                if response.text.strip():
                    self._tell("message", text=response.text)
                if response.stop_reason == "refusal":
                    return self._result("refused", response.text, "the model declined the request")
                if response.tool_calls:
                    self._count(response.tool_calls)
                    self.messages.append({"role": "user", "content": self._run_tools(response.tool_calls)})
                    continue
                fault = ("was cut off at the output limit" if response.stop_reason == "max_tokens" else
                         "was cut off at the end of the context window"
                         if response.stop_reason == "model_context_window_exceeded" else
                         "was empty" if not response.text.strip() else "")
                if fault:
                    self.malformed_streak += 1
                    self.messages.append({"role": "user", "content": [text(
                        f"Your last message {fault}. Call a tool to go on with the task, or give your "
                        "final answer.")]})
                    continue
                self.malformed_streak, self.repeat_streak, self._last_calls = 0, 0, ""   # a proper answer ends both rows
                if self.finish_check is None:
                    return self._result("answered", response.text)
                passed, output = self.finish_check()
                if self.log is not None:
                    self.log.record("check", "finish-check", outcome="ok" if passed else "error")
                if passed:
                    return self._result("answered", response.text, checked=True)
                self.messages.append({"role": "user", "content": [text(
                    "The task is not finished: the check command the harness ran after your answer "
                    "failed. Its output follows.\n" + wrap(output, "finish-check"))]})
        except StopRun as stop:
            return self._result("stopped", reason=str(stop))
        except ContextOverflow:
            return self._result("error", reason="the conversation does not fit the context window and cannot be made smaller")
        except ProviderError as error:
            return self._result("error", reason=str(error))

    def _result(self, status: str, answer: str = "", reason: str = "", checked: bool | None = None) -> Result:
        if checked is None and self.finish_check is not None:
            checked = False
        return Result(status, answer, reason, self.turns, self.cost, checked)

    def _tell(self, event: str, **details) -> None:
        if self.observer is not None:
            self.observer(event, details)

    def _count(self, calls: list[dict]) -> None:
        signature = json.dumps([[c["name"], c.get("input")] for c in calls], sort_keys=True, default=str)
        self.repeat_streak = self.repeat_streak + 1 if signature == self._last_calls else 1
        self._last_calls = signature
        bad = any(malformed(self.tools.get(c["name"]), c.get("input") or {}) for c in calls)
        self.malformed_streak = self.malformed_streak + 1 if bad else 0

    def _complete(self, schemas: list[dict]) -> Response:
        try:
            return self.model.complete(self.system, self.messages, schemas)
        except ContextOverflow:
            if self.compaction is None or not self.compaction.compact(self):
                raise
            return self.model.complete(self.system, self.messages, schemas)

    def _log_decision(self, call: dict, args, effect: str, rule: str, reason: str) -> None:
        if self.log is not None:
            self.log.record("decision", call["name"], args if isinstance(args, dict) else {"arguments": args},
                            call=call["id"], effect=effect, rule=rule, reason=reason)

    def _run_tools(self, calls: list[dict]) -> list[dict]:
        blocks: list[dict] = []
        surfaced: list[str] = []
        for call in calls:
            tool, args = self.tools.get(call["name"]), call.get("input") or {}
            started = False
            self._tell("tool_call", id=call["id"], name=call["name"], args=args)
            try:
                problem = malformed(tool, args)
                if problem:
                    self._log_decision(call, args, "deny", "malformed-call", problem)
                    raise ValueError(f"malformed call to {call['name']}: {problem}")
                try:
                    decision = self.gate(call["name"], args) if self.gate else None
                except Exception as error:
                    self._log_decision(call, args, "deny", "policy-error", f"{type(error).__name__}: {error}")
                    raise
                refused = decision is not None and not decision.allowed
                self._log_decision(call, args, "deny" if refused else "allow", getattr(decision, "rule", "no-gate"),
                                   getattr(decision, "reason", ""))
                if refused:
                    raise PermissionError(f"refused by rule {decision.rule}: {decision.reason}")
                started = True
                output, failed = tool.run(**args), False
            except Exception as error:  # the model is told what went wrong and can try again
                output, failed = f"ERROR: {type(error).__name__}: {error}", True
            content = truncate(str(output)).encode("utf-8", "replace").decode()   # providers reject half a character
            if self.log is not None and started:
                # outcome: the tool ran or raised. exit: what the command itself returned.
                extra = {"exit": exit_status(content)} if call["name"] == "bash" and not failed else {}
                self.log.record("result", call["name"], call=call["id"], outcome="error" if failed else "ok",
                                output_sha256=hashlib.sha256(content.encode()).hexdigest(),
                                output_length=len(content), **extra)
            self._tell("tool_result", id=call["id"], name=call["name"], failed=failed, output=content)
            if started and not tool.trusted_output:  # what a tool produced is data; the harness's own words are not
                content = wrap(content, f"tool:{call['name']}")
            block = {"type": "tool_result", "tool_use_id": call["id"], "content": content}
            if failed:
                block["is_error"] = True
            blocks.append(block)
            if self.context is not None and started and tool.path_arg and args.get(tool.path_arg):
                try:
                    surfaced += self.context.touched(args[tool.path_arg])
                except (OSError, ValueError):
                    pass   # it cannot be opened; the tool has said so
        return blocks + [text(part) for part in surfaced]
