"""The fold bar offers undo compaction and routes it to the controller; the dead restore stub is gone. The chat page
does not render in the headless driver (w1-h1-g48), so this reads the page script itself."""

from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt" / "assets" / "chat_render.js").read_text()


def test_the_bar_offers_undo_and_routes_it():
    assert "act-undo-fold" in JS and "act-restore" not in JS
    assert "undoCompaction(e.target.closest('.compaction'))" in JS
    assert "window._bridgeCall('undo_compaction'" in JS


def test_the_bridge_and_controller_take_it():
    from craftwerk.ui_qt.bridge import _CompactionBridge as ChatBridge
    from craftwerk.ui_qt.agent_controller import AgentSessionController

    assert callable(getattr(ChatBridge, "undo_compaction", None))
    assert callable(getattr(AgentSessionController, "undo_compaction", None))
