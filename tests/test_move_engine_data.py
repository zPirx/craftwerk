"""The move script plans engine rows alone, refuses an existing target, and moves exactly the plan on --apply."""

import importlib.util
import sqlite3
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "move_engine_data", Path(__file__).resolve().parent.parent / "tools" / "migrate" / "move_engine_data.py"
)
med = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(med)


def _project(root):
    dc = root / ".craftwerk"
    for d in ("skills/a", "hooks", "reference", "context", "scripts", "logs"):
        (dc / d).mkdir(parents=True)
    for f in (
        "agent.json",
        "agent_instructions.md",
        "ignore",
        "craftwerk_settings.json",
        "excludes.txt",
        "logs/compaction_20260101_000000.md",
        "logs/last_run.log",
        "skills/a/SKILL.md",
    ):
        (dc / f).write_text("x")
    with sqlite3.connect(str(dc / "session_store.db")) as c:
        c.execute("pragma journal_mode=wal")
        c.execute("create table t (v)")
        c.execute("insert into t values (1)")
    c.close()
    return dc


def test_plan_names_engine_rows_alone(tmp_path):
    _project(tmp_path)
    moves, refusals = med.plan_moves(tmp_path)
    names = sorted(s.relative_to(tmp_path / ".craftwerk").as_posix() for s, _ in moves)
    assert refusals == []
    assert names == [
        "agent.json",
        "agent_instructions.md",
        "hooks",
        "ignore",
        "logs/compaction_20260101_000000.md",
        "reference",
        "session_store.db",
        "skills",
    ]


def test_existing_target_and_relative_path_refuse(tmp_path):
    _project(tmp_path)
    (tmp_path / ".agentkern").mkdir()
    (tmp_path / ".agentkern" / "agent.json").write_text("{}")
    assert med.plan_moves(tmp_path)[1] == [str(tmp_path / ".agentkern" / "agent.json") + ": target exists"]
    assert med.plan_moves(Path("rel"))[1] == ["rel: not an absolute path"]
    assert med.main([str(tmp_path), "--apply"]) == 1
    assert (tmp_path / ".craftwerk" / "agent.json").exists()


def test_apply_moves_the_plan_and_backs_up_the_store(tmp_path):
    _project(tmp_path)
    assert med.main([str(tmp_path)]) == 0
    assert (tmp_path / ".craftwerk" / "agent.json").exists()
    assert med.main([str(tmp_path), "--apply"]) == 0
    ak, dc = tmp_path / ".agentkern", tmp_path / ".craftwerk"
    assert (ak / "skills" / "a" / "SKILL.md").exists() and (ak / "logs" / "compaction_20260101_000000.md").exists()
    assert sorted(p.name for p in dc.iterdir()) == [
        "context",
        "craftwerk_settings.json",
        "excludes.txt",
        "logs",
        "scripts",
    ]
    assert [p.name for p in (dc / "logs").iterdir()] == ["last_run.log"]
    assert (ak / ".gitignore").read_text() == "*\n"
    backups = list(ak.glob("session_store.db.bak_premove_*"))
    assert len(backups) == 1
    with sqlite3.connect(str(backups[0])) as c:
        assert c.execute("select v from t").fetchall() == [(1,)]
