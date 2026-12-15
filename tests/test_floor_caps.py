"""Every hand-written width cap on a panel is qtflex FloorCap, so a child can never floor the window edge."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt"
CAPPED = {
    "components/context.py": {"ContextPanel": 120},
    "components/scripts.py": {"ScriptsPanel": 120},
    "components/logs.py": {"DynamicLogPane": 60, "LogsPanel": 200},
    "main_window_layout.py": {"_TitleBar": 60},
}


def _classes(rel):
    return [n for n in ast.walk(ast.parse((ROOT / rel).read_text())) if isinstance(n, ast.ClassDef)]


def test_the_caps_are_floorcap():
    for rel, want in CAPPED.items():
        found = {c.name: c for c in _classes(rel) if c.name in want}
        assert set(found) == set(want), rel
        for name, c in found.items():
            assert [b.id for b in c.bases if isinstance(b, ast.Name)][0] == "FloorCap", name
            floor = [s.value.value for s in c.body if isinstance(s, ast.Assign) and s.targets[0].id == "FLOOR_W"]
            assert floor == [want[name]], name


def test_no_hand_cap_remains():
    for path in ROOT.rglob("*.py"):
        for c in _classes(path.relative_to(ROOT)):
            names = [f.name for f in c.body if isinstance(f, ast.FunctionDef)]
            assert "minimumSizeHint" not in names, f"{path.name}:{c.name} caps its hint by hand; use FloorCap"


def test_floorcap_lowers_and_never_raises():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget, QHBoxLayout, QPushButton
    from qtflex import FloorCap

    app = QApplication.instance() or QApplication([])

    class Wide(FloorCap, QWidget):
        FLOOR_W = 60

    w = Wide()
    lay = QHBoxLayout(w)
    for i in range(6):
        lay.addWidget(QPushButton("button %d" % i))
    assert QWidget.minimumSizeHint(w).width() > 60 and w.minimumSizeHint().width() == 60
    narrow = Wide()
    assert narrow.minimumSizeHint().width() <= 60
    assert app is not None
