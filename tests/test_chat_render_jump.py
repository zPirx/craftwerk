"""The compaction navigation cluster is wired in the page script: jump line, auto-jump, lazy hover preview.
The chat page does not render in the headless driver (w1-h1-g48), so this reads the script itself."""

from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt" / "assets" / "chat_render.js").read_text()


def _body(name):
    i = JS.index("function " + name + "(")
    return JS[i : JS.index("\n  }\n", i)]


def test_the_jump_line_follows_the_setting():
    line = _body("compactionJumpLine")
    assert "\\u2192 jump" in line and "if (cfg().auto_jump_compaction) jumpToCompaction(bar.id);" in line
    assert "scrollIntoView" in _body("jumpToCompaction")
    assert "window.compactionJumpLine   = compactionJumpLine;" in JS


def test_the_preview_is_asked_once_per_bar_on_hover():
    i = JS.index("let _previewTimer = null;")
    hover = JS[i : JS.index("function setFoldPreview(", i)]
    assert "bar.getAttribute('data-preview')" in hover and "'preview_folded_range'" in hover
    assert "bar.setAttribute('data-preview', 'done');" in _body("setFoldPreview")


def test_replay_never_draws_a_jump_line():
    replay = (
        Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt" / "chat_replay_manager.py"
    ).read_text()
    assert "compactionJumpLine" not in replay
