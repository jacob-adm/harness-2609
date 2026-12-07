"""Threshold compaction: keep the task and a recent tail, merge the rest into one summary."""
from __future__ import annotations

import json
from dataclasses import dataclass

from .provider import MalformedResponse, text

DEFAULT_BUFFER = 16_000
SUMMARY_MARK = "[Summary of the earlier conversation]\n"
PREVIOUS_MARK = "[Summary to update]\n"
SUMMARY_SYSTEM = (
    "You maintain the running summary of a coding agent's work. You are given the summary so "
    "far, if any, and the part of the transcript that came after it. Return one updated summary. "
    "Keep decisions made, files changed, commands that mattered and their outcome, and anything "
    "unresolved. Do not drop a point from the summary so far unless the new transcript supersedes it."
)
# Thinking blocks belong to the conversation that produced them. Once a summary replaces earlier
# messages they are left out; whether the provider would still accept them was not tested.
THINKING = ("thinking", "redacted_thinking")


def estimate_tokens(system: str, messages: list[dict]) -> int:
    return (len(system) + len(json.dumps(messages))) // 4


def _has_tool_result(message: dict) -> bool:
    return any(b.get("type") == "tool_result" for b in message["content"])


def _is_summary(message: dict) -> bool:
    first = message["content"][0] if message["content"] else {}
    return first.get("type") == "text" and first.get("text", "").startswith(SUMMARY_MARK)


def _transcript(messages: list[dict]) -> str:
    lines = []
    for message in messages:
        for block in message["content"]:
            if block.get("type") in THINKING:
                continue
            body = block.get("text") if block.get("type") == "text" else json.dumps(block)
            lines.append(f"{message['role']}: {body[:4000]}")
    return "\n".join(lines)


@dataclass
class Compaction:
    """A policy that compacts before a turn, and the routine the loop reuses on overflow."""

    buffer_tokens: int | None = None   # None: DEFAULT_BUFFER, or a quarter of a window too small for it
    keep_tail: int = 6
    count: int = 0

    def before_turn(self, agent) -> None:
        window = agent.model.context_window
        buffer = min(DEFAULT_BUFFER, window // 4) if self.buffer_tokens is None else self.buffer_tokens
        if agent.context_tokens >= window - buffer:
            self.compact(agent)

    def compact(self, agent) -> bool:
        """Replace the middle of the conversation with a merged summary.

        False, with the conversation as it was, if there is nothing to merge or no whole summary came back.
        """
        messages = agent.messages
        start = max(1, len(messages) - self.keep_tail)
        # A tool result must stay with the call before it: begin the tail at an assistant message.
        while start < len(messages) and (messages[start]["role"] != "assistant"):
            start += 1
        has_previous = len(messages) > 1 and _is_summary(messages[1])
        middle = messages[2 if has_previous else 1:start]
        # In a continued session the current task is not the first message. It is kept as it is too.
        current = [m for m in middle if m is agent.task]
        middle = [m for m in middle if m is not agent.task]
        if not middle:
            return False
        request = ""
        if has_previous:
            request += PREVIOUS_MARK + messages[1]["content"][0]["text"][len(SUMMARY_MARK):] + "\n\n"
        request += "[Transcript since then]\n" + _transcript(middle)
        try:
            reply = agent.model.complete(SUMMARY_SYSTEM, [{"role": "user", "content": [text(request)]}], [])
        except MalformedResponse:
            return False
        agent.cost += reply.cost
        if reply.stop_reason in ("max_tokens", "model_context_window_exceeded", "refusal") or not reply.text.strip():
            return False
        tail = [m if m["role"] == "user" else
                {"role": m["role"], "content": [b for b in m["content"] if b.get("type") not in THINKING]}
                for m in messages[start:]]
        agent.messages = [messages[0],
                          {"role": "user", "content": [text(SUMMARY_MARK + reply.text)]},
                          *current, *tail]
        if agent.context is not None:
            agent.context.forget_unless_in(tail)
        agent.context_tokens = estimate_tokens(agent.system, agent.messages)
        self.count += 1
        return True
