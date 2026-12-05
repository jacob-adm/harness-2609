"""Adapter for the Anthropic Messages API, through the vendor's client library."""
from __future__ import annotations

import json
import pathlib

import anthropic

from .provider import ContextOverflow, Response

FALLBACK_BETA = "server-side-fallback-2026-07-01"
CACHE_WRITE, CACHE_READ = 1.25, 0.1  # price of cached input relative to plain input


def load_models() -> dict:
    return json.loads((pathlib.Path(__file__).parent / "models.json").read_text(encoding="utf-8"))


class AnthropicModel:
    def __init__(self, model_id: str | None = None, client: anthropic.Anthropic | None = None):
        data = load_models()
        self.model_id = model_id or data["default"]
        self.info = data["models"][self.model_id]
        self.context_window = self.info["context_window"]
        # Credentials come from the library's own resolution: an API key in the
        # environment, or the sign-in stored by the vendor's command-line tool.
        self.client = client or anthropic.Anthropic()

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Response:
        request = dict(model=self.model_id, max_tokens=self.info["max_tokens"], system=system,
                       messages=messages, cache_control={"type": "ephemeral"},
                       output_config={"effort": self.info["effort"]})
        if tools:
            request["tools"] = tools
        try:
            if self.info.get("refusal_fallback"):
                message = self.client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **request)
            else:
                message = self.client.messages.create(**request)
        except anthropic.BadRequestError as error:
            if self._over_window(system, messages, tools):
                raise ContextOverflow(str(error)) from error
            raise
        usage = message.usage
        written = getattr(usage, "cache_creation_input_tokens", 0) or 0
        read = getattr(usage, "cache_read_input_tokens", 0) or 0
        price_in, price_out = self.info["input_per_mtok"], self.info["output_per_mtok"]
        cost = ((usage.input_tokens + written * CACHE_WRITE + read * CACHE_READ) * price_in
                + usage.output_tokens * price_out) / 1_000_000
        return Response(content=message.to_dict()["content"], stop_reason=message.stop_reason,
                        input_tokens=usage.input_tokens + written + read,
                        output_tokens=usage.output_tokens, cost=cost)

    def _over_window(self, system: str, messages: list[dict], tools: list[dict]) -> bool:
        """Whether a rejected request was too large, by counting it and not by reading the error text."""
        try:
            extra = {"tools": tools} if tools else {}
            counted = self.client.messages.count_tokens(
                model=self.model_id, system=system, messages=messages, **extra)
        except anthropic.APIError:
            return False
        return counted.input_tokens >= self.context_window
