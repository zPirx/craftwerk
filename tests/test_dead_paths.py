"""A favorite or a preset naming a path that no longer exists says so instead of passing as live."""

import json


class _Cfg:
    def __init__(self, favs):
        self.settings = {"favorites": favs}

    def save(self):
        pass


def test_a_missing_favorite_is_marked(qapp, tmp_path):
    from craftwerk.ui_qt.components.favorites import FavoritesPanel

    (tmp_path / "here.py").write_text("")
    panel = FavoritesPanel(tmp_path, _Cfg(["here.py", "src/dev_center/gone.py"]))
    texts = [panel.list.item(i).text() for i in range(panel.list.count())]
    assert any(t.strip() == "gone.py  (missing)" for t in texts)
    assert any(t.strip() == "here.py" for t in texts)


def test_a_preset_load_counts_only_files_that_exist(tmp_path):
    from craftwerk.ui_qt.shared.context import SimpleProjectContext as ProjectContext

    (tmp_path / "here.py").write_text("")
    ctx_dir = tmp_path / ".craftwerk" / "context"
    ctx_dir.mkdir(parents=True)
    (ctx_dir / "old.json").write_text(json.dumps({"files": ["here.py", "src/dev_center/gone.py"]}))
    ctx = ProjectContext.__new__(ProjectContext)
    ctx.project_root, ctx.file_cache = tmp_path, []
    ctx._refresh_file_cache_if_stale = lambda: None
    applied = []
    ctx._apply_selection = lambda paths, action="replace": applied.extend(paths)
    status = ctx._load_context_by_name("old")
    assert applied == ["here.py"]
    assert "1 files selected" in status and "1 explicit file(s) no longer exist" in status
