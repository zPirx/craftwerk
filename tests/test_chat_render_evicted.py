"""An evicted container wears a badge with the tokens it freed and a restore button that reaches the controller;
the chat page does not render in the headless driver (w1-h1-g48), so this reads the page script itself."""

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt" / "assets" / "chat_render.js").read_text()


def test_badge_is_drawn_on_evict_and_replay_and_cleared_on_restore():
    body = JS[JS.index("function markToolEvicted(") : JS.index("window.markToolEvicted")]
    assert "evictedBadge(el, stub)" in body
    assert "if (_o.indexOf('[evicted') === 0) evictedBadge(el, _o);" in JS
    restored = JS[JS.index("function markToolRestored(") : JS.index("window.markToolRestored")]
    assert "clearEvictedBadge(el)" in restored


def test_the_badge_reads_the_stub_count():
    rx = re.search(r"var m = /(.+?)/\.exec", JS).group(1).replace("\\\\", "\\")
    assert re.search(rx, "[evicted big.py \u2014 ~3k tok reclaimed]").group(1) == "3k"
    assert re.search(rx, "[evicted a.py \u2014 ~420 tok reclaimed]").group(1) == "420"


def test_restore_routes_before_the_header_toggle():
    assert JS.index("act-unevict')) {") < JS.index("const toolHeader = e.target.closest('.tool-header');")
    assert "window._bridgeCall('restore_evicted_tool', [t.id])" in JS
