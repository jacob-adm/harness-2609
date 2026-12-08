"""Per-model data: everything that differs between models is read from a data file, not from code.

The built-in file ships with the package. A user file with the same shape can add models or
replace entries; ``default`` in the user file replaces the built-in default.
"""
from __future__ import annotations

import json
import pathlib

BUILTIN = pathlib.Path(__file__).parent / "models.json"
REQUIRED = {"provider", "context_window", "max_tokens"}
EDIT_MATCH = ("exact", "fuzzy")   # how search_replace finds its place; exact when not given


class ModelError(Exception):
    """The model data is wrong, or names a model or provider that does not exist."""


def load_models(*extra: pathlib.Path) -> dict:
    data = json.loads(BUILTIN.read_text(encoding="utf-8"))
    for path in extra:
        if path is None or not pathlib.Path(path).is_file():
            continue
        try:
            more = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ModelError(f"{path}: not valid JSON: {error}") from error
        if not isinstance(more, dict) or not isinstance(more.get("models", {}), dict):
            raise ModelError(f'{path}: must be an object whose "models" is an object')
        for model_id, info in more.get("models", {}).items():
            check(info, f"{path}: model {model_id}")
        data["models"].update(more.get("models", {}))
        data["default"] = more.get("default", data["default"])
        if not isinstance(data["default"], str):
            raise ModelError(f"{path}: default must be the name of a model")
    return data


def check(info, name: str) -> None:
    """Raise ModelError, beginning with ``name``, for an entry that cannot be used."""
    if not isinstance(info, dict):
        raise ModelError(f"{name}: must be an object")
    missing = sorted((REQUIRED | ({"base_url"} if info.get("provider") == "openai-compatible" else set())) - set(info))
    if missing:
        raise ModelError(f"{name}: missing {', '.join(missing)}")
    for key in ("context_window", "max_tokens"):
        if type(info[key]) is not int or info[key] <= 0:
            raise ModelError(f"{name}: {key} must be a number of tokens")
    for key in ("input_per_mtok", "output_per_mtok", "cache_write_multiplier", "cache_read_multiplier", "timeout"):
        if type(info.get(key, 1)) not in (int, float) or info.get(key, 1) < 0:
            raise ModelError(f"{name}: {key} must be a number")
    for key in ("provider", "api_key_env", "effort"):   # null is the same as not given, where that is possible
        if not isinstance(info.get(key, ""), str) and (info[key] is not None or key in REQUIRED):
            raise ModelError(f"{name}: {key} must be text")
    if "base_url" in info and not str(info["base_url"]).startswith(("http://", "https://")):
        raise ModelError(f"{name}: base_url must begin with http:// or https://")
    if info.get("edit_match", "exact") not in EDIT_MATCH:
        raise ModelError(f"{name}: edit_match must be one of {', '.join(EDIT_MATCH)}")
    buffer = info.get("compaction_buffer", 1)
    if not isinstance(buffer, int) or not 0 < buffer < info["context_window"]:
        raise ModelError(f"{name}: compaction_buffer must be a number of tokens below context_window")


def make_model(model_id: str | None = None, user_dir: pathlib.Path | None = None):
    """The adapter for one model, chosen by the ``provider`` field of its entry."""
    data = load_models(pathlib.Path(user_dir) / "models.json" if user_dir else None)
    model_id = model_id or data["default"]
    if model_id not in data["models"]:
        raise ModelError(f"no model named {model_id}; known: {', '.join(sorted(data['models']))}")
    info = data["models"][model_id]
    if info["provider"] == "anthropic":
        from .anthropic_provider import AnthropicModel
        return AnthropicModel(model_id, info)
    if info["provider"] == "openai-compatible":
        from .openai_provider import OpenAICompatibleModel
        return OpenAICompatibleModel(model_id, info)
    raise ModelError(f"model {model_id}: unknown provider {info['provider']}")
