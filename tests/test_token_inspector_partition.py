"""The inspector's sections reconcile to its total, and a refresh with no data leaves the tree painting."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _payload():
    m = [
        dict(kind="turn", in_assembler=1, seq=1, tokens=10, role="user"),
        dict(kind="turn", in_assembler=1, seq=2, tokens=20, role="tool_result", path="/a.py", in_context=1),
        dict(kind="turn", in_assembler=1, seq=3, tokens=30, role="tool_result", path="/b.py", in_context=2),
        dict(kind="turn", in_assembler=1, seq=4, tokens=40, skill_span="lint", skill_span_id=4),
        dict(kind="turn", in_assembler=0, seq=5, tokens=50, in_context=0, full_tokens=500),
        dict(kind="summary", in_assembler=1, seq=6, tokens=60),
    ]
    return {"manifest": m, "baseline": 100, "total": 0, "files": [{"path": "/a.py", "status": "active"}]}


def test_the_sections_reconcile():
    from craftwerk.ui_qt.components.token_inspector import partition_manifest

    p = partition_manifest(_payload())
    assert (p["file_tok"], p["conv_tok"], p["skill_tok"], p["comp_tok"]) == (20, 40, 40, 60)
    assert p["chat_tok"] == 100 and p["live_tok_by_path"] == {"/a.py": 20}
    assert p["restore_full"] == 100 + 10 + 20 + 30 + 40 + 500 + 60
    assert [i["seq"] for i in p["inactive"]] == [5]


def test_a_head_file_costs_the_whole_tail_and_a_tail_file_almost_nothing():
    from craftwerk.ui_qt.components.token_inspector import partition_manifest, position_badge

    m = [
        dict(kind="turn", in_assembler=1, seq=2, tokens=500, role="tool_result", path="/head.py", in_context=1),
        dict(kind="turn", in_assembler=1, seq=3, tokens=800, role="user"),
        dict(kind="summary", in_assembler=1, seq=9, covers_from_seq=4, tokens=200),
        dict(kind="turn", in_assembler=1, seq=10, tokens=100, role="tool_result", path="/tail.py", in_context=1),
        dict(kind="turn", in_assembler=0, seq=11, tokens=999, role="tool_result", path="/gone.py", in_context=0),
    ]
    head = position_badge(m, 100, "/head.py")
    assert head == {"offset": 100, "tokens": 500, "after": 1100, "zone": "head"}
    tail = position_badge(m, 100, "/tail.py")
    assert tail == {"offset": 1600, "tokens": 100, "after": 0, "zone": "tail"}
    assert position_badge(m, 100, "/gone.py") is None
    assert set(partition_manifest({"manifest": m, "baseline": 100})["file_pos"]) == {"/head.py", "/tail.py"}


def test_an_empty_refresh_keeps_the_tree_painting():
    from PySide6.QtWidgets import QApplication
    from craftwerk.ui_qt.components.token_inspector import TokenInspectorPanel

    QApplication.instance() or QApplication([])
    ctrl = SimpleNamespace(
        context_inspector_data=_payload,
        window=SimpleNamespace(app_config=SimpleNamespace(settings={}, save=lambda: None)),
    )
    panel = TokenInspectorPanel(ctrl)
    panel.show()
    panel.refresh()
    assert panel._total.text() == "260 tokens" and panel._tree.topLevelItemCount() == 5
    ctrl.context_inspector_data = lambda: None
    panel.refresh()
    assert panel._total.text() == "0 tok" and panel._tree.updatesEnabled()
