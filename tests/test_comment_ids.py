"""No comment or docstring carries a patch, item or step id, and docstrings stay short, in every Python file.

A ratchet: a file holds exactly its CEILING of breaks, so cleaning one lowers its number here and a new file starts at
0. The history an id names lives in git and the patch log; a reader of the code has no store to resolve it in.
"""
import ast
import io
import re
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ID = re.compile(r"\bpatch\s?\d+|\br-\d{2,4}\b|\bzpi-\d+|\bwg-\d+|\[[a-z0-9-]+-v\d\]|^#\s*\d{3,4}[a-z]?\b"
                r"|\(\d{3,4}[a-z]?\)|\b\d{3,4}[a-z]?:"
                r"|\b\d{3,4}[a-z]?/\d{3,4}[a-z]?\b", re.I)
ALIAS = re.compile(r"\bas _[A-Za-z]*\d{2,4}[a-z]?\b")
# breaks per file: comments with an id + docstrings with an id + long docstrings + id-suffixed aliases
CEILING = {  # the breaks a file holds today; a file not named here holds 0
    "src/craftwerk/bench.py": 2,
    "src/craftwerk/main.py": 25,
    "src/craftwerk/ui_qt/agent_thread.py": 3,
    "src/craftwerk/ui_qt/bridge.py": 9,
    "src/craftwerk/ui_qt/chat_replay_manager.py": 13,
    "src/craftwerk/ui_qt/components/__init__.py": 7,
    "src/craftwerk/ui_qt/components/active_files.py": 30,
    "src/craftwerk/ui_qt/components/activity.py": 1,
    "src/craftwerk/ui_qt/components/approval.py": 3,
    "src/craftwerk/ui_qt/components/chat.py": 40,
    "src/craftwerk/ui_qt/components/context.py": 5,
    "src/craftwerk/ui_qt/components/diff.py": 1,
    "src/craftwerk/ui_qt/components/explorer.py": 11,
    "src/craftwerk/ui_qt/components/export.py": 18,
    "src/craftwerk/ui_qt/components/favorites.py": 2,
    "src/craftwerk/ui_qt/components/file_tree.py": 16,
    "src/craftwerk/ui_qt/components/library.py": 1,
    "src/craftwerk/ui_qt/components/logs.py": 20,
    "src/craftwerk/ui_qt/components/monaco.py": 5,
    "src/craftwerk/ui_qt/components/panel_base.py": 29,
    "src/craftwerk/ui_qt/components/scripts.py": 1,
    "src/craftwerk/ui_qt/components/settings/__init__.py": 5,
    "src/craftwerk/ui_qt/components/settings/agent.py": 12,
    "src/craftwerk/ui_qt/components/settings/gpu.py": 1,
    "src/craftwerk/ui_qt/components/settings/server.py": 22,
    "src/craftwerk/ui_qt/components/settings/system.py": 2,
    "src/craftwerk/ui_qt/components/settings/ui.py": 13,
    "src/craftwerk/ui_qt/components/skill_panel.py": 14,
    "src/craftwerk/ui_qt/components/skill_store.py": 27,
    "src/craftwerk/ui_qt/components/snapshots_panel.py": 3,
    "src/craftwerk/ui_qt/components/status.py": 8,
    "src/craftwerk/ui_qt/components/store_browser.py": 1,
    "src/craftwerk/ui_qt/components/terminal.py": 53,
    "src/craftwerk/ui_qt/components/token_inspector.py": 27,
    "src/craftwerk/ui_qt/components/workshop.py": 2,
    "src/craftwerk/ui_qt/components/workspace.py": 20,
    "src/craftwerk/ui_qt/main_window.py": 42,
    "src/craftwerk/ui_qt/main_window_layout.py": 8,
    "src/craftwerk/ui_qt/main_window_presets.py": 1,
    "src/craftwerk/ui_qt/main_window_styles.py": 4,
    "src/craftwerk/ui_qt/project_picker.py": 14,
    "src/craftwerk/ui_qt/shared/__init__.py": 6,
    "src/craftwerk/ui_qt/shared/confirm.py": 1,
    "src/craftwerk/ui_qt/shared/context.py": 6,
    "src/craftwerk/ui_qt/shared/host_keys.py": 1,
    "src/craftwerk/ui_qt/shared/logs.py": 4,
    "src/craftwerk/ui_qt/shared/model_overrides.py": 3,
    "src/craftwerk/ui_qt/shared/patterns.py": 1,
    "src/craftwerk/ui_qt/shared/processes.py": 23,
    "src/craftwerk/ui_qt/shared/projects.py": 5,
    "src/craftwerk/ui_qt/shared/tab_history.py": 1,
    "src/craftwerk/ui_qt/shared/theme.py": 12,
    "src/craftwerk/ui_qt/shared/threads.py": 17,
    "src/craftwerk/ui_qt/shared/wheel_filter.py": 2,
    "tests/conftest.py": 5,
    "tests/fakes.py": 1,
    "tests/test_agent_events.py": 1,
    "tests/test_agent_review.py": 1,
    "tests/test_chat_image_attach.py": 1,
    "tests/test_compaction_bridge_slots.py": 2,
    "tests/test_font_scale.py": 2,
    "tests/test_responsive_bar.py": 1,
    "tests/test_responsive_header.py": 1,
    "tests/test_restore_selection_after_export.py": 1,
    "tests/test_theme.py": 1,
    "tools/qtprobe.py": 1,
}


def breaks(path):
    src = path.read_text(encoding="utf-8")
    out = [f"{path.name}:{t.start[0]} comment {t.string[:60]!r}"
           for t in tokenize.generate_tokens(io.StringIO(src).readline)
           if t.type == tokenize.COMMENT and ID.search(t.string)]
    tree = ast.parse(src)
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            d = ast.get_docstring(n) or ""
            line = getattr(n, "lineno", 1)
            limit = 10 if isinstance(n, ast.Module) else 3
            if ID.search(d):
                out.append(f"{path.name}:{line} docstring with an id")
            if len(d.splitlines()) > limit:
                out.append(f"{path.name}:{line} docstring of {len(d.splitlines())} lines")
        body = getattr(n, "body", None)
        if isinstance(body, list):  # a string statement past the first is no docstring, only dead text
            out += [f"{path.name}:{st.lineno} string statement" for st in body[1:] if isinstance(st, ast.Expr)
                    and isinstance(st.value, ast.Constant) and isinstance(st.value.value, str)]
    out += [f"{path.name} alias {m}" for m in ALIAS.findall(src)]
    return out


def files():
    return sorted([*(ROOT / "src").rglob("*.py"), *(ROOT / "tests").rglob("*.py"), *(ROOT / "tools").rglob("*.py"),
                   ROOT / "run.py"])


def test_each_file_holds_exactly_its_ceiling():
    off = {}
    for f in files():
        rel = f.relative_to(ROOT).as_posix()
        n = len(breaks(f))
        if n != CEILING.get(rel, 0):
            off[rel] = (n, CEILING.get(rel, 0), breaks(f)[:3])
    assert off == {}, "a file over its ceiling gained a break; one under it lowers its ceiling here"


def test_every_ceiling_names_a_file():
    assert sorted(k for k in CEILING if not (ROOT / k).is_file()) == []
