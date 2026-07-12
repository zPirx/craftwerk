"""patch451 headless tests: staging carve-out, loader inertness, install,
pending_tasks primitives. Pure-layer rule (READ_FIRST s16)."""
import sqlite3
from pathlib import Path
import pytest

from agentkern import sandbox_policy as sp
from agentkern import store_db as db
from agentkern.skills import discover_skills, install_pending_skill

FM = "---\nname: {n}\ndescription: test skill {n}.\n---\nbody\n"


def _proj(tmp_path):
    (tmp_path / ".craftwerk" / "skills" / "alpha").mkdir(parents=True)
    (tmp_path / ".craftwerk" / "skills" / "alpha" / "SKILL.md").write_text(FM.format(n="alpha"))
    (tmp_path / ".craftwerk" / "pending_skills" / "beta").mkdir(parents=True)
    (tmp_path / ".craftwerk" / "pending_skills" / "beta" / "SKILL.md").write_text(FM.format(n="beta"))
    return tmp_path


def _conn():
    c = sqlite3.connect(":memory:")
    c.executescript(db._SCHEMA)
    c.executescript(db._FTS_SCHEMA)  # 1113
    db._migrate(c)
    return c


def test_staging_not_policy_bearing(tmp_path):
    p = _proj(tmp_path)
    assert not sp.is_policy_bearing(
        p / ".craftwerk" / "pending_skills" / "beta" / "SKILL.md", p)
    assert sp.is_policy_bearing(
        p / ".craftwerk" / "skills" / "alpha" / "SKILL.md", p)


def test_check_write_allows_staging_denies_live(tmp_path):
    p = _proj(tmp_path)
    ok = sp.check_write(p / ".craftwerk" / "pending_skills" / "beta" / "SKILL.md", p)
    assert ok, ok.reason
    deny = sp.check_write(p / ".craftwerk" / "skills" / "alpha" / "SKILL.md", p)
    assert not deny and deny.rule == "policy-bearing"


def test_loader_inert_then_install(tmp_path):
    p = _proj(tmp_path)
    names = {s.name for s in discover_skills(p, app_root=p)}  # app_root=p: no default skills
    assert "beta" not in names and "alpha" in names
    dst = install_pending_skill(p, "beta")
    assert (dst / "SKILL.md").exists()
    assert not (p / ".craftwerk" / "pending_skills" / "beta").exists()
    assert "beta" in {s.name for s in discover_skills(p, app_root=p)}
    with pytest.raises(FileNotFoundError):
        install_pending_skill(p, "beta")


def test_add_pending_task_roundtrip():
    conn = _conn()
    eid, seq = db.add_pending_task(conn, "skill_install", {"name": "beta"}, "s1")
    conn.commit()
    row = conn.execute("SELECT kind, status FROM pending_tasks WHERE event_id=?",
                       (eid,)).fetchone()
    assert row == ("skill_install", "pending")
    ev = conn.execute("SELECT stream, type, seq FROM events WHERE id=?", (eid,)).fetchone()
    assert ev[0] == "session" and ev[1] == "pending_task" and ev[2] == seq
    db.set_pending_task_status(conn, eid, "done")
    assert conn.execute("SELECT status FROM pending_tasks WHERE event_id=?",
                        (eid,)).fetchone()[0] == "done"
