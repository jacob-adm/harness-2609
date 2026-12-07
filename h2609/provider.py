"""The interface between the loop and a model, and a scripted model for tests.

Messages use one neutral shape everywhere in the harness: a list of
``{"role": "user" | "assistant", "content": [block, ...]}`` where a block is a
dict with a ``type`` of ``text``, ``tool_use`` or ``tool_result``. Blocks of any
other type that a provider returns are kept and sent back unchanged.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Protocol


class ContextOverflow(Exception):
    """The request was larger than the model's context window."""


class MalformedResponse(Exception):
    """The model wrote a tool call that its server could not parse, so there is no response."""


class ProviderError(Exception):
    """The model server cannot be reached, refused the request or sent something that is not a response."""


@dataclass
class Response:
    content: list[dict]
    stop_reason: str = "end_turn"
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0

    @property
    def tool_calls(self) -> list[dict]:
        return [b for b in self.content if b.get("type") == "tool_use"]

    @property
    def text(self) -> str:
        return "\n".join(b["text"] for b in self.content if b.get("type") == "text")


class Model(Protocol):
    context_window: int

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Response: ...


def text(value: str) -> dict:
    return {"type": "text", "text": value}


def tool_use(call_id: str, name: str, **args) -> dict:
    return {"type": "tool_use", "id": call_id, "name": name, "input": args}


@dataclass
class ScriptedModel:
    """Returns fixed responses in order and records every request it receives.

    An item in ``script`` that is an exception is raised instead of returned.
    """

    script: list
    context_window: int = 1_000_000
    requests: list[dict] = field(default_factory=list)

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Response:
        self.requests.append({"system": system, "messages": copy.deepcopy(messages), "tools": tools})
        if len(self.requests) > len(self.script):
            raise AssertionError("the scripted model was asked for more responses than it holds")
        item = self.script[len(self.requests) - 1]
        if isinstance(item, Exception):
            raise item
        return item
