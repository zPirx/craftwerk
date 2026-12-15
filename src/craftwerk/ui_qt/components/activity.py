"""Activity hub: one events source, read through lenses - each lens a query over the spine of one session.

A lens names its columns and how it reads; the economics lens prices each send from the prompt ledger. The store
is opened read-only (store_browser.open_ro)."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from craftwerk.ui_qt.shared import theme

ROW_LIMIT = 500


@dataclass(frozen=True)
class ActivityLens:
    """A named view over the spine: its column headers and its read(conn, session_id) -> rows of cells."""

    name: str
    columns: tuple
    read: object


def _events(where):
    def read(conn, sid):
        return conn.execute(
            "SELECT seq, ts, stream, type FROM events WHERE session_id = ? " + where + " ORDER BY seq DESC LIMIT ?",
            (sid, ROW_LIMIT),
        ).fetchall()

    return read


def _files(conn, sid):
    return conn.execute(
        "SELECT e.seq, e.ts, f.tool, f.file_path, substr(COALESCE(f.sha, ''), 1, 8) FROM events e "
        "JOIN fs_commits f ON f.event_id = e.id WHERE e.session_id = ? OR e.session_id IS NULL "
        "ORDER BY e.seq DESC LIMIT ?",
        (sid, ROW_LIMIT),
    ).fetchall()


def _ts(text):
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def _economics(conn, sid):
    """Per send: tokens in, the delta from the previous send, cache reused, reprocessed, seconds since the previous
    send. Newest first; an old store without the prompt ledger reads as no rows."""
    try:
        rows = conn.execute(
            "SELECT e.seq, e.ts, p.total, p.cache, p.processed FROM prompt_ledger p JOIN events e ON e.id = p.event_id "
            "WHERE e.session_id = ? ORDER BY e.seq",
            (sid,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    out, prev = [], None
    for seq, ts, total, cache, processed in rows:
        delta = "" if prev is None else f"{total - prev[2]:+d}"
        t0, t1 = (_ts(prev[1]) if prev else None), _ts(ts)
        secs = f"{(t1 - t0).total_seconds():.1f}" if t0 and t1 else ""
        out.append((seq, ts, total, delta, cache, processed, secs))
        prev = (seq, ts, total)
    return list(reversed(out))[:ROW_LIMIT]


LENSES = (
    ActivityLens("all events", ("seq", "time", "stream", "type"), _events("")),
    ActivityLens("chat", ("seq", "time", "stream", "type"), _events("AND stream = 'chat'")),
    ActivityLens("session", ("seq", "time", "stream", "type"), _events("AND stream = 'session'")),
    ActivityLens("file edits", ("seq", "time", "tool", "file", "commit"), _files),
    ActivityLens(
        "economics", ("seq", "time", "tokens in", "delta", "cache reused", "reprocessed", "seconds since"), _economics
    ),
)


def read_lens(lens, session_id, text="", path=None):
    """Rows of one lens for a session, as strings, keeping those with text in any cell (case-insensitive)."""
    from craftwerk.ui_qt.components.store_browser import open_ro

    conn = open_ro(path)
    if conn is None:
        return []
    try:
        rows = [tuple("" if c is None else str(c) for c in r) for r in lens.read(conn, session_id)]
    finally:
        conn.close()
    needle = text.strip().lower()
    return [r for r in rows if not needle or any(needle in c.lower() for c in r)]


class ActivityPanel(QWidget):
    """The activity hub: a lens picker, a filter, and the lens rows of the current chat session."""

    def __init__(self, project_root, session_fn=None, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.project_root = project_root
        self._session_fn = session_fn or (lambda: "qt_session")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.lens = QComboBox()
        self.lens.addItems([x.name for x in LENSES])
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("filter")
        self.count = QLabel("")
        self.count.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        refresh = QPushButton("refresh")
        refresh.setStyleSheet(f"QPushButton {{ background: transparent; color: {theme.LINK_ALT}; border: none; }}")
        top.addWidget(self.lens)
        top.addWidget(self.filter, 1)
        top.addWidget(self.count)
        top.addWidget(refresh)
        layout.addLayout(top)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setStyleSheet(f"background: {theme.EDITOR_BG}; border: none;")
        layout.addWidget(self.table, 1)
        self.lens.currentIndexChanged.connect(self.refresh)
        self.filter.textChanged.connect(self.refresh)
        refresh.clicked.connect(self.refresh)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.refresh()

    def current_lens(self):
        return LENSES[max(self.lens.currentIndex(), 0)]

    def refresh(self, *_):
        """Re-read the current lens and repaint the table."""
        lens = self.current_lens()
        try:
            rows = read_lens(lens, self._session_fn(), self.filter.text())
        except sqlite3.Error as e:
            rows, self._error = [], str(e)
        self.table.setSortingEnabled(False)
        self.table.clear()
        self.table.setColumnCount(len(lens.columns))
        self.table.setHorizontalHeaderLabels(list(lens.columns))
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                it = QTableWidgetItem(text)
                if c == 1:
                    it.setData(Qt.ItemDataRole.ToolTipRole, text)
                self.table.setItem(r, c, it)
        self.count.setText(f"{len(rows)} rows" + (" (newest first)" if rows else ""))
