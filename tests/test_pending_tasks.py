"""patch456: list_pending_tasks headless (s16 rule)."""
import sqlite3
from dev_center.core import store_db


def _conn():
    c = sqlite3.connect(":memory:")
    c.executescript("""
      CREATE TABLE events(id TEXT PRIMARY KEY, ts TEXT, seq INTEGER UNIQUE,
                          stream TEXT, type TEXT, session_id TEXT);
      CREATE TABLE seq_counter(id INTEGER PRIMARY KEY, value INTEGER);
      INSERT INTO seq_counter VALUES (0, 0);
      CREATE TABLE pending_tasks(event_id TEXT, kind TEXT, payload_json TEXT,
                                 status TEXT DEFAULT 'pending');
    """)
    return c


def test_list_pending_tasks_filters():
    c = _conn()
    e1, _ = store_db.add_pending_task(c, "skill_install", {"name": "a"})
    e2, _ = store_db.add_pending_task(c, "skill_install", {"name": "b"})
    store_db.add_pending_task(c, "other", {"x": 1})
    c.commit()
    rows = store_db.list_pending_tasks(c, kind="skill_install")
    assert [r["event_id"] for r in rows] == [e1, e2]  # seq order
    store_db.set_pending_task_status(c, e1, "done")
    c.commit()
    rows = store_db.list_pending_tasks(c, kind="skill_install")
    assert [r["event_id"] for r in rows] == [e2]
    assert len(store_db.list_pending_tasks(c, status=None)) == 3
