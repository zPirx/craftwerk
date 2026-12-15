"""The per-file read cap craftwerk applies outside the engine, by the engine's one rule.

agentkern.compaction.read_token_cap: the user's max_read_tokens dial when set, else half the active model's
context window. The window is n_ctx in the active model's YAML under ~/.config/craftwerk/models."""

from pathlib import Path

import yaml

MODELS_DIR = Path.home() / ".config" / "craftwerk" / "models"
_cache = {}


def active_model_server(settings):
    """Host, port and context_hard_limit (n_ctx) of the model settings names as llm_model; localhost:8080 else."""
    model_name = settings.get("llm_model", "")
    if model_name and MODELS_DIR.exists():
        files = sorted(MODELS_DIR.glob("*.yaml")) + sorted((MODELS_DIR / "tmp").glob("*.override.yaml"))
        stamp = (model_name, tuple((f.name, f.stat().st_mtime_ns) for f in files))
        if _cache.get("stamp") == stamp:
            return dict(_cache["value"])
        for f in files:
            try:
                data = yaml.safe_load(f.read_text()) or {}
            except Exception:
                continue
            if data.get("model_name") != model_name:
                continue
            from craftwerk.ui_qt.shared import model_overrides as _mo

            sp = _mo.merged_params(model_name, data)  # a Settings override of n_ctx or port counts
            host = sp.get("host", "127.0.0.1")
            port = sp.get("port", "8080")
            nctx = sp.get("n_ctx")
            try:
                hard = int(nctx) if nctx is not None else None
            except (TypeError, ValueError):
                hard = None
            value = {"host": str(host), "port": str(port), "context_hard_limit": hard}
            _cache.update(stamp=stamp, value=value)
            return dict(value)
    return {"host": "127.0.0.1", "port": "8080"}


def cap_tokens(settings):
    """Tokens one file read may bring into context."""
    from agentkern.compaction import read_token_cap

    return read_token_cap(settings, active_model_server(settings).get("context_hard_limit"))


def cap_chars(settings):
    """cap_tokens in characters, the unit read_file truncates at."""
    return cap_tokens(settings) * 4
