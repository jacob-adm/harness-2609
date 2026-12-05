"""The agent loop: call the model, run the tool calls it returns in order, repeat."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .compaction import estimate_tokens
from .context import ContextFiles
from .policies import Policy, StopRun
from .provider import ContextOverflow, Model, Response, text
from .tools import Tool, truncate


@dataclass
class Result:
    status: str  # "answered", "stopped", "refused" or "error"
    text: str = ""
    reason: str = ""
    turns: int = 0
    cost: float = 0.0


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
    messages: list[dict] = field(default_factory=list)
    turns: int = 0
    cost: float = 0.0
    context_tokens: int = 0

    def run(self, task: str) -> Result:
        self.messages = [{"role": "user", "content": [text(task)]}]
        self.context_tokens = estimate_tokens(self.system, self.messages)
        schemas = [t.schema for t in self.tools.values()]
        try:
            while True:
                for policy in self.policies:
                    policy.before_turn(self)
                response = self._complete(schemas)
                self.turns += 1
                self.cost += response.cost
                self.context_tokens = (response.input_tokens + response.output_tokens
                                       or estimate_tokens(self.system, self.messages))
                self.messages.append({"role": "assistant", "content": response.content})
                if response.stop_reason == "refusal":
                    return self._result("refused", response.text, "the model declined the request")
                if not response.tool_calls:
                    return self._result("answered", response.text)
                self.messages.append({"role": "user", "content": self._run_tools(response.tool_calls)})
        except StopRun as stop:
            return self._result("stopped", reason=str(stop))
        except ContextOverflow:
            return self._result("error", reason="the conversation does not fit the context window after compaction")

    def _result(self, status: str, answer: str = "", reason: str = "") -> Result:
        return Result(status, answer, reason, self.turns, self.cost)

    def _complete(self, schemas: list[dict]) -> Response:
        try:
            return self.model.complete(self.system, self.messages, schemas)
        except ContextOverflow:
            if self.compaction is None or not self.compaction.compact(self):
                raise
            return self.model.complete(self.system, self.messages, schemas)

    def _run_tools(self, calls: list[dict]) -> list[dict]:
        blocks: list[dict] = []
        surfaced: list[str] = []
        for call in calls:
            tool, args = self.tools.get(call["name"]), call.get("input") or {}
            started = False
            try:
                if tool is None:
                    raise KeyError(f"no tool named {call['name']}")
                decision = self.gate(call["name"], args) if self.gate else None
                refused = decision is not None and not decision.allowed
                if self.log is not None:
                    self.log.record("decision", call["name"], args, call=call["id"],
                                    effect="deny" if refused else "allow",
                                    rule=getattr(decision, "rule", "no-gate"),
                                    reason=getattr(decision, "reason", ""))
                if refused:
                    raise PermissionError(f"refused by rule {decision.rule}: {decision.reason}")
                started = True
                output, failed = tool.run(**args), False
            except Exception as error:  # the model is told what went wrong and can try again
                output, failed = f"ERROR: {type(error).__name__}: {error}", True
            if self.log is not None and started:
                self.log.record("result", call["name"], call=call["id"], outcome="error" if failed else "ok")
            block = {"type": "tool_result", "tool_use_id": call["id"], "content": truncate(str(output))}
            if failed:
                block["is_error"] = True
            blocks.append(block)
            if self.context is not None and tool is not None and tool.path_arg and args.get(tool.path_arg):
                surfaced += self.context.touched(args[tool.path_arg])
        return blocks + [text(part) for part in surfaced]
