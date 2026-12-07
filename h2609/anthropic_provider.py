"""Adapter for the Anthropic Messages API, through the vendor's client library."""
from __future__ import annotations

import anthropic

from .provider import ContextOverflow, ProviderError, Response

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicModel:
    def __init__(self, model_id: str, info: dict, client: anthropic.Anthropic | None = None):
        self.model_id, self.info = model_id, info
        self.context_window = self.info["context_window"]
        # Credentials come from the library's own resolution: an API key in the
        # environment, or the sign-in stored by the vendor's command-line tool.
        self.client = client or anthropic.Anthropic()

    def complete(self, system: str, messages: list[dict], tools: list[dict]) -> Response:
        request = dict(model=self.model_id, max_tokens=self.info["max_tokens"], system=system,
                       messages=messages)
        if self.info.get("effort"):
            request["output_config"] = {"effort": self.info["effort"]}
        if self.info.get("cache_control"):
            request["cache_control"] = self.info["cache_control"]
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
            raise ProviderError(str(error)) from error
        except anthropic.AnthropicError as error:   # the library has already tried a passing fault again
            raise ProviderError(f"{type(error).__name__}: {error}") from error
        except TypeError as error:
            if "authentication" not in str(error):
                raise
            raise ProviderError(str(error)) from error   # how the library says that it found no credentials
        usage = message.usage
        written = getattr(usage, "cache_creation_input_tokens", 0) or 0
        read = getattr(usage, "cache_read_input_tokens", 0) or 0
        price_in, price_out = self.info.get("input_per_mtok", 0.0), self.info.get("output_per_mtok", 0.0)
        cache_write, cache_read = self.info.get("cache_write_multiplier", 1.0), self.info.get("cache_read_multiplier", 1.0)
        cost = ((usage.input_tokens + written * cache_write + read * cache_read) * price_in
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
