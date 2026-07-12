"""Headless pytest for the Tier-0 discipline scan (seed row #14's own rule)."""
import pytest
from agentkern import discipline, store_db


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(store_db, "db_path", lambda: tmp_path / "s.db")
    store_db._ensured_paths.clear()
    c = store_db.connect()
    eid, _ = store_db.append_event(c, "session", "discipline_row", "t")
    c.execute('INSERT INTO discipline(event_id, rule, mechanism, phase, scope,'
              ' surface, trigger_op, trigger_pattern, "check", maturity,'
              " enforcement, source_refs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
              (eid, "consume-splice must reinstate", "gate", "anchoring",
               "universal", "patch", "anchor_splice", r"replace\([^,]+,",
               "append-not-consume", "promoted", "advisory", "{}"))
    eid2, _ = store_db.append_event(c, "session", "discipline_row", "t")
    c.execute('INSERT INTO discipline(event_id, rule, mechanism, phase, scope,'
              ' surface, trigger_op, trigger_pattern, "check", maturity,'
              " enforcement, source_refs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
              (eid2, "shell-only gate", "gate", "git", "universal", "shell",
               "mutation_cmd", r"rm ", "echo present", "promoted", "advisory", "{}"))
    c.commit()
    return c


def test_scan_fires_on_match(conn):
    hits = discipline.scan_draft("x = t.replace(anchor, body)", "patch", conn)
    assert len(hits) == 1 and hits[0]["trigger_op"] == "anchor_splice"


def test_scan_respects_surface(conn):
    assert discipline.scan_draft("rm foo", "patch", conn) == []
    assert len(discipline.scan_draft("rm foo", "shell", conn)) == 1


def test_no_match_no_hits(conn):
    assert discipline.scan_draft("a = b + c", "patch", conn) == []


def test_record_fires_emits_events(conn):
    hits = discipline.scan_draft("t.replace(a, b)", "patch", conn)
    note = discipline.record_fires(hits, "t", conn)
    assert "DISCIPLINE advisory" in note
    n = conn.execute("SELECT COUNT(*) FROM events WHERE type='gate_fired'").fetchone()[0]
    assert n == 1


def test_gates_well_formed(conn):
    for g in discipline.active_entries(conn):
        if g["mechanism"] == "gate":
            assert g["trigger_pattern"] and g["check"]


def test_shell_surface_routing_1129(conn):
    """A shell-only gate fires via scan_draft(surface='shell'), silent on 'patch'."""
    eid, _ = store_db.append_event(conn, "session", "discipline_row", "t")
    conn.execute('INSERT INTO discipline(event_id, rule, mechanism, phase, scope,'
                 ' surface, trigger_op, trigger_pattern, "check", maturity,'
                 " enforcement, source_refs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                 (eid, "no add -A nested", "gate", "git", "universal", "shell",
                  "git_add", r"git .*add -A", "named files", "promoted",
                  "advisory", "{}"))
    conn.commit()
    assert len(discipline.scan_draft("cd qtflex && git add -A", "shell", conn)) >= 1
    assert discipline.scan_draft("cd qtflex && git add -A", "patch", conn) == []
