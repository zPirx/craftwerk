"""Tests for patch 30b-pre — the accurate token counter.

Covers the parts with real logic:
  - calibrated-fallback path (no vocab) never raises and is monotonic
  - exact tier when a real `tokenizers` vocab is available (skipped if the
    lib or a vocab isn't present — exact-ness is environment-dependent)
  - count_message handles each agent_types role
  - compaction.estimate_tokens delegates to the counter and falls back to
    the len//4 heuristic without raising
  - session_store migration adds chat_turns.token_count idempotently

Run:
    python -m pytest tests/test_tokenizer.py -q
"""

import importlib
import os
import sqlite3

import pytest

from dev_center.core import tokenizer as tok
from dev_center.core.agent_types import (
    UserMessage, AssistantMessage, ToolResultMessage, CompactionMessage,
    ToolCall,
)


# ── helpers ──────────────────────────────────────────────────────────
def _fresh_counter(**kw):
    """A counter that hasn't been cached, so we control its resolution."""
    return tok.TokenCounter(**kw)


def _vocab_available():
    try:
        import tokenizers  # noqa: F401
    except Exception:
        return None
    # The per-family cache path, or the bring-up /tmp file.
    p = tok._vocab_cache_path("qwen3")
    if p.exists():
        return str(p)
    from pathlib import Path
    tmp = Path("/tmp/qwen36_tokenizer.json")
    return str(tmp) if tmp.exists() else None


# ── calibrated fallback (always available) ───────────────────────────
def test_fallback_never_raises_and_counts():
    c = _fresh_counter(adapter_id="does-not-exist", vocab_path="/no/such/file")
    assert c.is_exact is False
    assert c.chars_per_token == pytest.approx(4.0)
    assert c.count_text("") == 0
    n = c.count_text("def hello(): return 42")
    assert n > 0


def test_fallback_monotonic():
    c = _fresh_counter(adapter_id="x", vocab_path="/no/such/file")
    short = c.count_text("hello")
    long = c.count_text("hello " * 100)
    assert long > short


def test_count_message_all_roles_fallback():
    c = _fresh_counter(adapter_id="x", vocab_path="/no/such/file")
    assert c.count_message(UserMessage(content="hello there")) > 0
    a = AssistantMessage(content="answer", thinking="reasoning here",
                         tool_calls=[ToolCall(id="1", name="read_file",
                                              args={"path": "a.py"})])
    assert c.count_message(a) > 0
    assert c.count_message(ToolResultMessage(content="output text")) > 0
    assert c.count_message(CompactionMessage(summary="a summary")) > 0


# ── exact tier (environment-dependent) ───────────────────────────────
def test_exact_tier_when_vocab_present():
    vocab = _vocab_available()
    if not vocab:
        pytest.skip("tokenizers lib or qwen3 vocab not present")
    c = _fresh_counter(adapter_id="qwen3", vocab_path=vocab)
    assert c.is_exact is True
    # exact count for a known short string is small and stable
    n = c.count_text("def hello(): return 42")
    assert 4 <= n <= 12
    # calibration pulled k off the default toward the measured vocab ratio
    assert 2.5 < c.chars_per_token < 6.0


# ── compaction delegation ────────────────────────────────────────────
def test_estimate_tokens_delegates_and_is_safe():
    from dev_center.core import compaction
    importlib.reload(compaction)
    u = UserMessage(content="hello world this is a test message")
    # must return a positive int and never raise, regardless of tier
    n = compaction.estimate_tokens(u)
    assert isinstance(n, int) and n > 0
    # the heuristic fallback is preserved and self-consistent
    assert compaction._heuristic_tokens(u) > 0


def test_estimate_tokens_falls_back_when_counter_unimportable(monkeypatch):
    from dev_center.core import compaction
    import sys
    # Force the counter import to fail inside estimate_tokens.
    monkeypatch.setitem(sys.modules, "dev_center.core.tokenizer", None)
    u = UserMessage(content="some content for the heuristic path")
    n = compaction.estimate_tokens(u)
    assert n == compaction._heuristic_tokens(u)


# ── session_store migration ──────────────────────────────────────────
def test_token_count_column_added_idempotently(tmp_path, monkeypatch):
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", str(tmp_path))
    from dev_center.core import session_store as store
    importlib.reload(store)
    c = store.connect()
    cols = {r[1] for r in c.execute("PRAGMA table_info(chat_turns)").fetchall()}
    assert "token_count" in cols
    assert store.get_user_version(c) >= 28
    c.close()
    # second connect must not raise (duplicate-column guard works)
    c2 = store.connect()
    cols2 = {r[1] for r in c2.execute("PRAGMA table_info(chat_turns)").fetchall()}
    assert "token_count" in cols2
    c2.close()
