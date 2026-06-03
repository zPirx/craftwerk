"""patch48 companion — exercise the controller's bridge slots directly.

These bypass QWebChannel entirely: they call expand_folded_range /
export_compaction as plain methods to confirm the Python logic is sound.
If these pass but the live buttons do nothing, the fault is the JS handshake
(see the System Log lines patch 48 adds), NOT these slots.
"""
import os
import types
import pytest


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("DEV_CENTER_PROJECT_ROOT", str(tmp_path))
    from dev_center.core import session_store as s
    # fresh connect creates schema under tmp_path/.dev_center
    c = s.connect(); c.close()
    return s


def _seed_folded(store, sid="qt_session"):
    """Create 3 turns, fold them (in_context=0), return their seq range."""
    from dev_center.core.agent_types import UserMessage, AssistantMessage
    msgs = [UserMessage(content="u1"),
            AssistantMessage(content="a1"),
            UserMessage(content="u2")]
    store.save_turns(msgs, sid)
    ids = [m.id for m in msgs]
    store.mark_out_of_context(ids, sid)
    c = store.connect()
    try:
        rng = c.execute(
            "SELECT MIN(e.seq), MAX(e.seq) FROM events e "
            "WHERE e.id IN (?,?,?)", ids).fetchone()
    finally:
        c.close()
    return rng[0], rng[1], ids


def test_load_folded_range_returns_folded(store):
    cf, ct, ids = _seed_folded(store)
    msgs = store.load_folded_range("qt_session", cf, ct)
    assert len(msgs) == 3
    assert [m.role for m in msgs] == ["user", "assistant", "user"]


def test_load_folded_range_open_bounds(store):
    cf, ct, ids = _seed_folded(store)
    # None bounds treated as open; still returns the folded turns
    assert len(store.load_folded_range("qt_session", None, ct)) == 3
    assert len(store.load_folded_range("qt_session", cf, None)) == 3


def test_load_folded_range_never_raises_on_garbage(store):
    # Both None -> empty list, no raise
    assert store.load_folded_range("qt_session", None, None) == []


class _FakePage:
    def __init__(self): self.scripts = []
    def runJavaScript(self, s, *a): self.scripts.append(s)


class _FakeChatPanel:
    def __init__(self): self.web_view = types.SimpleNamespace(
        page=lambda: _FakePageSingleton)


_FakePageSingleton = _FakePage()


class _FakeWindow:
    def __init__(self):
        self.chat_panel = types.SimpleNamespace(
            web_view=types.SimpleNamespace(page=lambda: _FakePageSingleton))
        self.workspace_panel = None
        self.project_context = None


def _make_controller(store, monkeypatch):
    # Build a controller without running its full __init__ (which needs Qt).
    from dev_center.ui_qt import agent_controller as ac
    ctrl = ac.AgentSessionController.__new__(ac.AgentSessionController)
    ctrl.window = _FakeWindow()
    ctrl.chat_session_id = "qt_session"
    ctrl.chat_history = []
    return ctrl


def test_expand_folded_range_renders_js(store, monkeypatch):
    cf, ct, ids = _seed_folded(store)
    ctrl = _make_controller(store, monkeypatch)
    _FakePageSingleton.scripts.clear()
    ctrl.expand_folded_range(cf, ct, "cmp-test")
    joined = " ".join(_FakePageSingleton.scripts)
    # Should bracket the render with begin/end and emit the 3 folded turns.
    assert "foldedExpandBegin" in joined
    assert "foldedExpandEnd" in joined
    assert "appendUser" in joined  # u1 / u2 rendered


def test_export_compaction_disk_writes_file(store, monkeypatch, tmp_path):
    ctrl = _make_controller(store, monkeypatch)
    # No project_root -> falls back to ~/.config; force project base instead.
    ctrl.window.project_context = types.SimpleNamespace(
        project_root=str(tmp_path))
    ctrl.export_compaction("cmp-test", "disk", "hello compaction")
    logs = list((tmp_path / ".dev_center" / "logs").glob("compaction_*.md"))
    assert logs, "expected a compaction_*.md to be written"
    assert "hello compaction" in logs[0].read_text(encoding="utf-8")
