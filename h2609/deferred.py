"""Deferred tool loading: past a threshold, external tools stay out of the request until searched for."""
from __future__ import annotations

import json
import re

from .tools import Tool

THRESHOLD = 15   # more tools than this and the external ones are held back
RESULTS = 5


def _score(tool: Tool, words: list[str]) -> int:
    name, description = tool.name.lower(), tool.description.lower()
    return sum(3 * (word in name) + (word in description) for word in words)


def offer(tools: dict[str, Tool], external: dict[str, Tool]) -> dict[str, Tool]:
    """Add external tools to ``tools``: all of them, or a search tool that adds them on demand.

    ``tools`` is the dictionary the loop reads before every model call, so a tool the search
    adds to it is offered from the next request on.
    """
    if len(tools) + len(external) <= THRESHOLD:
        tools.update(external)
        return tools
    held = dict(external)

    def search(query: str) -> str:
        words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]
        scored = sorted(((-_score(t, words), t.name) for t in held.values()))
        every = [name for _, name in scored
                 if words and all(w in (held[name].name + " " + held[name].description).lower() for w in words)]
        # Tools that match every word; if none does, tools that match any word.
        matches = [held[name] for name in (every or [name for score, name in scored if score < 0])]
        found = matches[:RESULTS]
        if not found:
            return f"no tool matches {query!r}. {len(held)} tools are available to search."
        for tool in found:
            tools[tool.name] = tool
        return ("These tools can be called from your next turn on:\n"
                + "\n".join(json.dumps(t.schema, sort_keys=True) for t in found)
                + (f"\n{len(matches) - len(found)} more tools match and are not shown. Search again with more "
                   "specific words to find them." if len(matches) > len(found) else ""))

    tools["tool_search"] = Tool(
        "tool_search",
        f"Find tools beyond the ones listed. {len(held)} more tools exist and are not listed here. "
        "Search by words from a tool's name or purpose; matching tools become callable on your next turn.",
        {"query": {"type": "string", "description": "Words to look for in tool names and descriptions."}},
        ["query"], search)
    return tools
