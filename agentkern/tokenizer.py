"""Token counting for Craftwerk — exact when possible, honest when not.

Introduced in patch 30b-pre. Replaces the blind `len // 4` heuristic that
compaction and the chat panel used. The aggregate of that heuristic was
fine (~4.0 chars/tok measured on the Qwen3.6 vocab), but the PER-MESSAGE
error is large: dense prose/JSON run ~4.4-4.7 c/t while code and short
tool-args run ~3.1-3.3. Compaction walks message-by-message, so the
variance — not the average — is what overshoots the context budget and
trips the "Response ended prematurely" error. This module gives an exact
count where a real tokenizer is available, and a calibrated fallback
otherwise.

Design (a strict, cached fallback ladder; never raises into callers):

    Tier A  local `tokenizers` Tokenizer loaded from a resolved
            tokenizer.json  -> EXACT, fast, offline. Preferred.
    Tier B  server /tokenize (llama.cpp)               -> EXACT, network.
            Used only for the persisted per-turn count, never live.
    Tier C  calibrated len/k                           -> instant estimate.
            k defaults to 4.0 (measured aggregate) and is re-calibrated
            against Tier A once it loads.

Scope of the vocab cache is PER MODEL FAMILY, not per project: the 12.8 MB
tokenizer.json lives at ~/.config/craftwerk/tokenizers/<adapter_id>.json
and is shared across every project. It is never copied into a project's
.craftwerk/.

Public surface:
    counter = get_counter(adapter_id="qwen3", server=None)
    counter.count_text("...")        -> int
    counter.count_message(msg)       -> int   (an agent_types dataclass)
    counter.is_exact                 -> bool
    counter.chars_per_token          -> float (calibrated k)
    count_text / count_message       -> module-level convenience on the
                                        default (lazily-built) counter.

This module imports nothing from the agent loop and degrades to Tier C if
`tokenizers` is missing or a vocab can't be found, so importing it can
never break a run.
"""

import json
import logging
import os
import shutil
from pathlib import Path

# Aggregate chars/token measured on the Qwen3.6-27B vocab across a mixed
# code+prose+JSON sample. Used as the blind fallback when no exact tier
# loads; re-derived from real text once Tier A is available.
_DEFAULT_CHARS_PER_TOKEN = 4.0

# Canonical source for a one-time fetch when no local vocab is present.
# adapter_id -> (hf_repo, filename). Only consulted as a last resort
# before the calibrated fallback; best-effort, failure is non-fatal.
_HF_SOURCES = {
    "qwen3": ("Qwen/Qwen3.6-27B", "tokenizer.json"),
}


def _config_root() -> Path:
    return Path(os.environ.get("DEV_CENTER_CONFIG",
                               Path.home() / ".config" / "craftwerk"))


def _vocab_cache_path(adapter_id: str) -> Path:
    safe = (adapter_id or "default").replace("/", "_")
    return _config_root() / "tokenizers" / f"{safe}.json"


class TokenCounter:
    """One model family's counter. Resolution is lazy and cached: the
    first count_* call that needs an exact tier triggers resolution; if it
    fails, the counter stays on the calibrated estimate for its lifetime
    (no repeated load attempts hammering disk/network)."""

    def __init__(self, adapter_id: str = "default", server: dict | None = None,
                 vocab_path: str | None = None):
        self.adapter_id = adapter_id or "default"
        self.server = server  # {"host","port"} for the optional Tier B
        self._explicit_vocab = Path(vocab_path) if vocab_path else None
        self._tk = None              # loaded tokenizers.Tokenizer (Tier A)
        self._resolved = False       # have we attempted resolution yet
        self._chars_per_token = _DEFAULT_CHARS_PER_TOKEN

    # ── properties ───────────────────────────────────────────────────
    @property
    def is_exact(self) -> bool:
        self._ensure_resolved()
        return self._tk is not None

    @property
    def chars_per_token(self) -> float:
        self._ensure_resolved()
        return self._chars_per_token

    # ── resolution ───────────────────────────────────────────────────
    def _ensure_resolved(self):
        if self._resolved:
            return
        self._resolved = True
        try:
            from tokenizers import Tokenizer  # noqa: F401
        except Exception as e:
            logging.info("[tokenizer] `tokenizers` not importable (%s) — "
                         "using calibrated estimate.", e)
            return
        path = self._resolve_vocab_path()
        if path is None:
            logging.info("[tokenizer] no vocab for adapter '%s' — using "
                         "calibrated estimate.", self.adapter_id)
            return
        try:
            from tokenizers import Tokenizer
            self._tk = Tokenizer.from_file(str(path))
            self._calibrate()
            logging.info("[tokenizer] exact tier active for '%s' (%s, "
                         "k=%.3f).", self.adapter_id, path.name,
                         self._chars_per_token)
        except Exception as e:
            logging.warning("[tokenizer] failed to load vocab %s (%s) — "
                            "using calibrated estimate.", path, e)
            self._tk = None

    def _resolve_vocab_path(self) -> Path | None:
        # 1. explicit override
        if self._explicit_vocab and self._explicit_vocab.exists():
            return self._explicit_vocab
        # 2. per-family cache
        cache = _vocab_cache_path(self.adapter_id)
        if cache.exists():
            return cache
        # 3. seed cache from a freshly-fetched /tmp file if one is sitting
        #    there (the manual fetch path used during bring-up)
        tmp = Path("/tmp/qwen36_tokenizer.json")
        if self.adapter_id == "qwen3" and tmp.exists():
            try:
                cache.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tmp, cache)
                return cache
            except Exception:
                pass
        # 4. last resort: one-time best-effort HF fetch
        src = _HF_SOURCES.get(self.adapter_id)
        if src:
            fetched = self._try_fetch(src[0], src[1], cache)
            if fetched:
                return fetched
        return None

    def _try_fetch(self, repo: str, filename: str, dest: Path) -> Path | None:
        url = f"https://huggingface.co/{repo}/resolve/main/{filename}"
        try:
            import urllib.request
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(dest.suffix + ".part")
            with urllib.request.urlopen(url, timeout=30) as r, \
                    open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            tmp.replace(dest)
            logging.info("[tokenizer] fetched vocab for '%s' from %s.",
                         self.adapter_id, repo)
            return dest
        except Exception as e:
            logging.info("[tokenizer] vocab fetch failed (%s) — calibrated "
                         "estimate.", e)
            try:
                if 'tmp' in dir() and Path(tmp).exists():
                    Path(tmp).unlink()
            except Exception:
                pass
            return None

    def _calibrate(self):
        """Re-derive k from the exact tier on a fixed mixed sample so the
        Tier-C fallback (used live) agrees with the loaded vocab."""
        samples = [
            "def hello(): return 42",
            "The quick brown fox jumps over the lazy dog. " * 5,
            '{"role":"assistant","content":"check file_tools module"}',
            "import os\nfrom pathlib import Path\n\ndef f(p):\n    return p\n",
        ]
        try:
            tot_c = sum(len(s) for s in samples)
            tot_t = sum(len(self._tk.encode(s).ids) for s in samples)
            if tot_t > 0:
                self._chars_per_token = tot_c / tot_t
        except Exception:
            pass  # keep the default k

    # ── counting ─────────────────────────────────────────────────────
    def count_text(self, text: str) -> int:
        if not text:
            return 0
        # patch562: content-keyed memo - context turns are append-only-
        # immutable, yet manifest/inspector/counter re-tokenized the whole
        # context per refresh (66% of ALL runtime, py-spy). Size-capped.
        _k = (len(text), hash(text))
        _m = getattr(self, "_count_memo562", None)
        if _m is None:
            _m = self._count_memo562 = {}
        _v = _m.get(_k)
        if _v is not None:
            return _v
        self._ensure_resolved()
        if self._tk is not None:
            try:
                _v = len(self._tk.encode(text).ids)
            except Exception:
                _v = None
        if _v is None:
            _v = self._estimate(text)
        if len(_m) > 50000:
            _m.clear()  # crude cap; rebuilt cheaply
        _m[_k] = _v
        return _v

    def _estimate(self, text: str) -> int:
        if not text:
            return 0
        return int(len(text) / self._chars_per_token)

    def count_message(self, m, include_thinking: bool = True) -> int:  # 1067
        """Count an agent_types dataclass. Mirrors the structure the old
        compaction.estimate_tokens used, but on real (or calibrated)
        token counts rather than len//4 of each part."""
        role = getattr(m, "role", "")
        if role == "user":
            return self.count_text(str(getattr(m, "content", "")))
        if role == "assistant":
            t = self.count_text(getattr(m, "content", "") or "")
            think = getattr(m, "thinking", None) if include_thinking else None  # 1067
            if think:
                t += self.count_text(think)
            for tc in getattr(m, "tool_calls", []) or []:
                try:
                    args = json.dumps(getattr(tc, "args", {}) or {})
                except Exception:
                    args = str(getattr(tc, "args", ""))
                t += self.count_text(getattr(tc, "name", "")) + self.count_text(args)
            return t
        if role == "tool_result":
            return self.count_text(getattr(m, "content", "") or "")
        if role == "compaction":
            return self.count_text(getattr(m, "summary", "") or "")
        # Unknown shape: estimate off whatever text it carries.
        return self.count_text(getattr(m, "content", "") or "") or 50


# ── module-level default counter ─────────────────────────────────────
_counters: dict = {}


def get_counter(adapter_id: str = "default", server: dict | None = None,
                vocab_path: str | None = None) -> TokenCounter:
    """Return a cached TokenCounter for a model family. Counters are keyed
    by adapter_id so a multi-model session reuses the right vocab."""
    key = adapter_id or "default"
    c = _counters.get(key)
    if c is None:
        c = TokenCounter(adapter_id=key, server=server, vocab_path=vocab_path)
        _counters[key] = c
    return c


def count_text(text: str, adapter_id: str = "default") -> int:
    return get_counter(adapter_id).count_text(text)


def count_message(m, adapter_id: str = "default", include_thinking: bool = True) -> int:  # 1067
    return get_counter(adapter_id).count_message(m, include_thinking=include_thinking)
