"""The store browser lists findings with provenance, reads any table, and cannot write the store."""

import sqlite3

import pytest


@pytest.fixture
def store(tmp_path, monkeypatch):
    db = tmp_path / "store.db"
    monkeypatch.setenv("AGENTKERN_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("AGENTKERN_DB_PATH", str(db))
    from agentkern.store_files import save_finding

    save_finding("src/a.py", "old fact", "the first body", "s1", tags=["parser"], skill="probe")
    save_finding("src/a.py", "new fact", "line one\nline two", "s1", source_from_seq=1, source_to_seq=3)
    save_finding("docs/b.md", "doc fact", "about docs", "s2")
    return db


def test_findings_with_provenance(store):
    from craftwerk.ui_qt.components.store_browser import open_ro, list_findings

    conn = open_ro(store)
    active = list_findings(conn)
    assert [f["title"] for f in active] == ["doc fact", "new fact"]
    new = active[1]
    assert new["paths"] == ["src/a.py"] and new["supersedes"] and new["source_from_seq"] == 1
    assert [f["title"] for f in list_findings(conn, "superseded")] == ["old fact"]
    assert len(list_findings(conn, "all")) == 3
    assert [f["title"] for f in list_findings(conn, "all", "DOCS/")] == ["doc fact"]


def test_read_only_and_tables(store):
    from craftwerk.ui_qt.components.store_browser import open_ro, table_counts, table_rows

    conn = open_ro(store)
    assert dict(table_counts(conn))["findings"] == 3
    cols, rows = table_rows(conn, "findings", limit=2)
    assert "title" in cols and len(rows) == 2
    with pytest.raises(ValueError):
        table_rows(conn, "findings; DROP TABLE events")
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM findings")


def test_no_store_yet(tmp_path):
    from craftwerk.ui_qt.components.store_browser import open_ro

    assert open_ro(tmp_path / "absent.db") is None


def test_the_panel_shows_both_lenses(qapp, store):
    from craftwerk.ui_qt.components.store_browser import StoreBrowserPanel

    p = StoreBrowserPanel(db_file=store)
    p.refresh()
    assert p.list.topLevelItemCount() == 2 and p.count_lbl.text() == "2 finding(s)"
    p.list.setCurrentItem(p.list.topLevelItem(1))
    shown = p.detail.toPlainText()
    assert "new fact" in shown and "line two" in shown and "supersedes" in shown and "seq 1 to 3" in shown
    p.lens.setCurrentText("Tables")
    names = [p.list.topLevelItem(i).text(0) for i in range(p.list.topLevelItemCount())]
    assert "findings" in names and "events" in names
    p.list.setCurrentItem(p.list.topLevelItem(names.index("findings")))
    assert p.rows.rowCount() == 3
