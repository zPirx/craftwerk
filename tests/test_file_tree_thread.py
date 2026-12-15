"""The file tree stats and scans on a worker thread; the GUI thread only builds items from plain rows."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


def _project(tmp_path):
    for rel in ("a.py", "pkg/b.py", "pkg/sub/c.txt", ".hidden/d"):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x" * 10)
    return tmp_path


def test_rows_put_each_folder_before_what_it_holds(tmp_path):
    from craftwerk.ui_qt.components.file_tree import tree_rows

    rows = tree_rows(_project(tmp_path), apply_excludes=False)
    seen = {""}
    for kind, parent, rel, _name, size, typ, date in rows:
        assert parent in seen, rel
        if kind == "dir":
            seen.add(rel)
            assert typ == "Folder" and size == ""
        else:
            assert size == "10.0 B" and date
    assert {r[2] for r in rows if r[0] == "file"} == {"a.py", "pkg/b.py", "pkg/sub/c.txt", ".hidden/d"}


def test_the_gui_build_makes_no_file_system_call(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from craftwerk.ui_qt.components import file_tree

    QApplication.instance() or QApplication([])
    proj = _project(tmp_path)
    rows = file_tree.tree_rows(proj, apply_excludes=False)
    model = file_tree.FileTreeModel(proj)
    model.show_icons = False

    def refuse(*a, **k):
        raise AssertionError("a file system call on the GUI thread")

    monkeypatch.setattr(os, "stat", refuse)
    model._build_tree(rows)
    monkeypatch.undo()
    top = sorted(model.item(i).text() for i in range(model.rowCount()))
    assert top == [".hidden", "a.py", "pkg"]
    pkg = next(model.item(i) for i in range(model.rowCount()) if model.item(i).text() == "pkg")
    assert sorted(pkg.child(i).text() for i in range(pkg.rowCount())) == ["b.py", "sub"]


def test_load_runs_on_the_tree_build_thread(tmp_path):
    from PySide6.QtWidgets import QApplication
    from craftwerk.ui_qt.components import file_tree

    app = QApplication.instance() or QApplication([])
    model = file_tree.FileTreeModel(_project(tmp_path))
    done = []
    model.modelLoaded.connect(lambda: done.append(1))
    model.load(apply_excludes=False)
    assert isinstance(model._scan_thread, file_tree._TreeBuildThread)
    model._scan_thread.wait(10000)
    for _ in range(50):
        app.processEvents()
        if done:
            break
    assert done and model.rowCount() == 3
