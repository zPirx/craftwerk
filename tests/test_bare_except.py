"""No bare except in craftwerk, and the projects list survives a corrupt file and an unmounted drive."""

import ast
import json
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "craftwerk"


def test_no_bare_except_in_the_source():
    bare = []
    for f in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                bare.append(f"{f.relative_to(SRC)}:{node.lineno}")
    assert bare == []


def _point(monkeypatch, tmp_path):
    from craftwerk.ui_qt.shared import projects

    monkeypatch.setattr(projects, "GLOBAL_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(projects, "PROJECTS_FILE", tmp_path / "projects.json")
    return projects


def test_a_corrupt_projects_file_is_moved_aside_not_overwritten(monkeypatch, tmp_path):
    projects = _point(monkeypatch, tmp_path)
    projects.PROJECTS_FILE.write_text("{not json")
    assert projects.load_projects() == []
    aside = list(tmp_path.glob("projects.json.corrupt-*"))
    assert len(aside) == 1 and aside[0].read_text() == "{not json"
    here = tmp_path / "here"
    here.mkdir()
    projects.save_project("here", str(here))
    assert aside[0].read_text() == "{not json"
    assert [p["path"] for p in json.loads(projects.PROJECTS_FILE.read_text())] == [str(here)]


def test_a_project_on_an_absent_folder_survives_a_save(monkeypatch, tmp_path):
    projects = _point(monkeypatch, tmp_path)
    here, gone = tmp_path / "here", tmp_path / "unmounted"
    here.mkdir()
    projects.PROJECTS_FILE.write_text(json.dumps([{"name": "gone", "path": str(gone)}]))
    projects.save_project("here", str(here))
    assert [p["path"] for p in projects.load_projects()] == [str(here)]
    saved = [p["path"] for p in json.loads(projects.PROJECTS_FILE.read_text())]
    assert saved == [str(here), str(gone)]
