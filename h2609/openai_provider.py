"""Generic adapter for servers that speak the OpenAI chat-completions protocol.

It uses the standard library only. Messages are translated from the harness's neutral
format (content blocks) to chat-completions messages and back.
"""
from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.request

from .provider import ContextOverflow, MalformedResponse, ProviderError, Response, text

OVERFLOW_CODES = {"context_length_exceeded", "string_above_max_length"}
UNPARSED_CALL = "error parsing tool call"   # Ollama, with HTTP 500, for a call that is not valid JSON
WAITS = (1.0, 4.0)   # seconds before the second and the third try of a fault that may pass
LONGEST_WAIT = 30.0  # however long the server asks for


def to_chat(system: str, messages: list[dict]) -> list[dict]:
    """Neutral messages as chat-completions messages. Thinking blocks are not sent."""
    out = [{"role": "system", "content": system}]
    for message in messages:
        blocks = message["content"]
        if message["role"] == "assistant":
            entry = {"role": "assistant",
                     "content": "".join(b["text"] for b in blocks if b["type"] == "text") or None}
            calls = [{"id": b["id"], "type": "function",
                      "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})}}
                     for b in blocks if b["type"] == "tool_use"]
            if calls:
                entry["tool_calls"] = calls
            out.append(entry)
            continue
        # Tool results must directly follow the assistant message that made the calls.
        out += [{"role": "tool", "tool_call_id": b["tool_use_id"], "content": str(b["content"])}
                for b in blocks if b["type"] == "tool_result"]
        said = "\n\n".join(b["text"] for b in blocks if b["type"] == "text")
        if said:
            out.append({"role": "user", "content": said})
    return out


def to_functions(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in tools]


def from_chat(reply: dict) -> tuple[list[dict], str]:
    """A chat-completions reply as neutral content blocks and a stop reason."""
    choice = reply["choices"][0]
    message = choice["message"]
    blocks = [text(message["content"])] if message.get("content") else []
    for call in message.get("tool_calls") or []:
        raw = call["function"].get("arguments") or "{}"
        try:
            args = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            args = raw   # left as text: the loop reports it to the model as a malformed call
        blocks.append({"type": "tool_use", "id": call.get("id") or f"call_{len(blocks)}",
                       "name": call["function"]["name"], "input": args})
    has_calls = any(b["type"] == "tool_use" for b in blocks)
    stop = "tool_use" if has_calls else {"length": "max_tokens", "content_filter": "refusal"}.get(
        choice.get("finish_reason"), "end_turn")
    return blocks, stop


class OpenAICompatibleModel:
    def __init__(self, model_id: str, info: dict):
        self.model_id, self.info = model_id, info
        self.context_window = info["context_window"]
        self.url = info["base_url"].rstrip("/") + "/chat/completions"
        self.key = os.environ.get(info["api_key_env"], "") if info.get("api_key_env") else ""

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Response:
        body = {"model": self.model_id, "messages": to_chat(system, messages),
                "max_tokens": self.info["max_tokens"]}
        if tools:
            body["tools"] = to_functions(tools)
        if self.info.get("effort"):
            body["reasoning_effort"] = self.info["effort"]
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(self.url, json.dumps(body).encode(), headers)
        raw = self._send(request)
        try:
            reply = json.loads(raw)
            content, stop = from_chat(reply)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            raise ProviderError(f"{self.url}: not a chat completion: {raw[:300].decode('utf-8', 'replace')}") from error
        usage = reply.get("usage") or {}
        tokens_in, tokens_out = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        cost = (tokens_in * self.info.get("input_per_mtok", 0.0)
                + tokens_out * self.info.get("output_per_mtok", 0.0)) / 1_000_000
        return Response(content=content, stop_reason=stop, input_tokens=tokens_in,
                        output_tokens=tokens_out, cost=cost)

    def _send(self, request: urllib.request.Request) -> bytes:
        """The body of the server's answer. A fault that may pass is tried again, at most twice."""
        for wait in (*WAITS, None):
            try:
                with urllib.request.urlopen(request, timeout=self.info.get("timeout", 600)) as answer:
                    return answer.read()
            except urllib.error.HTTPError as error:
                detail = _body(error)
                try:
                    code = (json.loads(detail).get("error") or {}).get("code")
                except (ValueError, AttributeError):
                    code = None
                if code in OVERFLOW_CODES:
                    raise ContextOverflow(detail) from error
                if error.code == 500 and UNPARSED_CALL in detail:
                    raise MalformedResponse(detail) from error
                fault, may_pass = f"HTTP {error.code}: {detail[:500]}", error.code in (408, 429) or error.code >= 500
                asked = error.headers.get("Retry-After", "")
                if wait is not None and asked.isdecimal():
                    wait = min(max(wait, float(asked)), LONGEST_WAIT)
            except (OSError, http.client.HTTPException) as error:
                reason = getattr(error, "reason", error)
                # A request that ran into its time limit would only run into it again.
                fault, may_pass = f"{type(reason).__name__}: {reason}", not isinstance(reason, TimeoutError)
            if wait is None or not may_pass:
                raise ProviderError(f"{self.url}: {fault}")
            time.sleep(wait)
        raise AssertionError("not reached")


def _body(error: urllib.error.HTTPError) -> str:
    try:
        return error.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        return "(the error's text could not be read)"
