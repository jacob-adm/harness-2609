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
        except ValueError as error:
            raise ModelError(f"{path}: not valid JSON: {error}") from error
        data["models"].update(more.get("models", {}))
        data["default"] = more.get("default", data["default"])
    for model_id, info in data["models"].items():
        missing = sorted(REQUIRED - set(info))
        if missing:
            raise ModelError(f"model {model_id}: missing {', '.join(missing)}")
        if info.get("edit_match", "exact") not in EDIT_MATCH:
            raise ModelError(f"model {model_id}: edit_match must be one of {', '.join(EDIT_MATCH)}")
        buffer = info.get("compaction_buffer", 1)
        if not isinstance(buffer, int) or not 0 < buffer < info["context_window"]:
            raise ModelError(f"model {model_id}: compaction_buffer must be a number of tokens below context_window")
    return data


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
