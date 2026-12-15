"""Store browser: a read-only tab over the engine's store, one lens per substrate.

The store is opened with SQLite's read-only mode, never through agentkern's connect(), which migrates on every
open; nothing here can write.
"""

import html
import json
import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from craftwerk.ui_qt.shared import theme

ROW_LIMIT = 200
LENSES = ("Findings", "Tables")
STATUSES = ("active", "superseded", "dropped", "all")
_OPTIONAL = ("skill", "source_from_seq", "source_to_seq", "supersedes")


def store_path():
    """The store file the engine uses for this project."""
    from agentkern.store_db import db_path

    return Path(db_path())


def open_ro(path=None):
    """A read-only connection to the store, or None when it does not exist yet."""
    p = Path(path) if path else store_path()
    if not p.is_file():
        return None
    return sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)


def _columns(conn, table):
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")').fetchall()]


def _json_list(text):
    try:
        v = json.loads(text or "[]")
    except ValueError:
        return []
    return v if isinstance(v, list) else []


def list_findings(conn, status="active", query=""):
    """Findings newest first, each with its provenance; status 'all' keeps every row; query filters title, body
    and paths, case-insensitively."""
    if "findings" not in table_names(conn):
        return []
    have = set(_columns(conn, "findings"))
    extra = [c for c in _OPTIONAL if c in have]
    cols = ["f.event_id", "f.title", "f.body", "f.relates_to_paths", "f.tags", "f.status"]
    cols += ["f." + c for c in extra] + ["e.ts", "e.seq", "e.session_id"]
    sql = "SELECT " + ", ".join(cols) + " FROM findings f LEFT JOIN events e ON e.id = f.event_id"
    args = []
    if status != "all":
        sql += " WHERE f.status = ?"
        args.append(status)
    sql += " ORDER BY e.seq DESC"
    out = []
    q = (query or "").lower()
    for row in conn.execute(sql, args).fetchall():
        names = ["event_id", "title", "body", "paths", "tags", "status"] + extra + ["ts", "seq", "session_id"]
        f = dict(zip(names, row, strict=False))
        f["paths"], f["tags"] = _json_list(f["paths"]), _json_list(f["tags"])
        if q and q not in " ".join([f["title"] or "", f["body"] or ""] + f["paths"]).lower():
            continue
        out.append(f)
    return out


def table_names(conn):
    return [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]


def table_counts(conn):
    return [(n, conn.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]) for n in table_names(conn)]


def table_rows(conn, name, limit=ROW_LIMIT):
    """(columns, rows) of the first rows of a table the store holds; refuses any other name."""
    if name not in table_names(conn):
        raise ValueError("no table " + repr(name))
    return _columns(conn, name), conn.execute(f'SELECT * FROM "{name}" LIMIT ?', (int(limit),)).fetchall()


def provenance_html(f):
    """The finding's body and where it came from, as HTML."""
    e = html.escape
    rows = [
        ("paths", ", ".join(f["paths"]) or "-"),
        ("tags", ", ".join(f["tags"]) or "-"),
        ("status", f["status"]),
        ("skill", f.get("skill") or "-"),
        ("session", f.get("session_id") or "-"),
        ("event", f"{f['event_id']} · seq {f.get('seq')} · {f.get('ts') or '-'}"),
    ]
    if f.get("source_from_seq") is not None:
        rows.append(("source turns", f"seq {f['source_from_seq']} to {f.get('source_to_seq')}"))
    if f.get("supersedes"):
        rows.append(("supersedes", f["supersedes"]))
    meta = "".join(
        f"<tr><td style='color:{theme.FG_MUTE}; padding-right:10px'>{e(k)}</td><td>{e(str(v))}</td></tr>"
        for k, v in rows
    )
    body = e(f["body"] or "").replace("\n", "<br>")
    return f"<h3>{e(f['title'] or '(untitled)')}</h3><p>{body}</p><hr><table>{meta}</table>"


class StoreBrowserPanel(QWidget):
    """One tab, one lens at a time: findings with provenance, or any table's first rows."""

    def __init__(self, app_config=None, parent=None, db_file=None):
        super().__init__(parent)
        self._db_file = db_file
        self._findings = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        self.lens = QComboBox()
        self.lens.addItems(LENSES)
        self.status = QComboBox()
        self.status.addItems(STATUSES)
        self.status.setToolTip("Which findings to list: the live ones, the ones a newer finding replaced, or all")
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("filter title, body or path")
        self.btn_refresh = QPushButton("Refresh")
        self.count_lbl = QLabel()
        self.count_lbl.setStyleSheet(f"color: {theme.FG_MUTE};")
        for w, stretch in (
            (QLabel("Lens:"), 0),
            (self.lens, 0),
            (self.status, 0),
            (self.filter, 1),
            (self.btn_refresh, 0),
            (self.count_lbl, 0),
        ):
            bar.addWidget(w, stretch)
        lay.addLayout(bar)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setStyleSheet(
            f"QTreeWidget {{ background:{theme.BG}; color:{theme.FG}; "
            f"border:1px solid {theme.HAIRLINE}; }} QTreeWidget::item:selected "
            f"{{ background:{theme.SELECT_BG}; color:{theme.FG_BRIGHT}; }}"
        )
        self.detail = QTextBrowser()
        self.detail.setStyleSheet(
            f"QTextBrowser {{ background:{theme.BG}; color:{theme.FG}; "
            f"border:1px solid {theme.HAIRLINE}; padding:8px; }}"
        )
        self.rows = QTableWidget()
        self.rows.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.right = QStackedWidget()
        self.right.addWidget(self.detail)
        self.right.addWidget(self.rows)
        self.split.addWidget(self.list)
        self.split.addWidget(self.right)
        self.split.setSizes([360, 640])
        lay.addWidget(self.split, 1)
        self.lens.currentIndexChanged.connect(lambda *_: self.refresh())
        self.status.currentIndexChanged.connect(lambda *_: self.refresh())
        self.filter.textChanged.connect(lambda *_: self.refresh())
        self.btn_refresh.clicked.connect(self.refresh)
        self.list.currentItemChanged.connect(self._show_current)
        from craftwerk.ui_qt.shared import column_mode

        self._app_config = app_config
        column_mode.install_column_mode(self.list, "store", lambda: self._app_config)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.refresh()

    def refresh(self):
        """Re-read the store for the current lens; an absent store shows as empty."""
        findings = self.lens.currentText() == "Findings"
        self.status.setVisible(findings)
        self.filter.setVisible(findings)
        # rebuilt with signals off: a clear moves the current row onto a row of the old lens
        self.list.blockSignals(True)
        self.list.clear()
        self.detail.clear()
        self.rows.clear()
        self.rows.setRowCount(0)
        self.right.setCurrentWidget(self.detail if findings else self.rows)
        conn = open_ro(self._db_file)
        if conn is None:
            self.list.blockSignals(False)
            self.count_lbl.setText("no store yet")
            return
        try:
            if findings:
                self._findings = list_findings(conn, self.status.currentText(), self.filter.text())
                self.list.setHeaderLabels(["finding", "path", "status"])
                for i, f in enumerate(self._findings):
                    it = QTreeWidgetItem([f["title"] or "(untitled)", (f["paths"] or [""])[0], f["status"]])
                    it.setData(0, Qt.ItemDataRole.UserRole, i)
                    self.list.addTopLevelItem(it)
                self.count_lbl.setText(f"{len(self._findings)} finding(s)")
            else:
                counts = table_counts(conn)
                self.list.setHeaderLabels(["table", "rows"])
                for name, n in counts:
                    it = QTreeWidgetItem([name, str(n)])
                    it.setData(0, Qt.ItemDataRole.UserRole, name)
                    self.list.addTopLevelItem(it)
                self.count_lbl.setText(f"{len(counts)} table(s)")
        finally:
            conn.close()
            self.list.blockSignals(False)
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        from craftwerk.ui_qt.shared import column_mode

        column_mode.start(self.list, "store", lambda: self._app_config)  # a lens change rebuilds the columns
        if self.list.topLevelItemCount():
            self.list.setCurrentItem(self.list.topLevelItem(0))

    def _show_current(self, item, _prev=None):
        if item is None:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if self.lens.currentText() == "Findings":
            self.detail.setHtml(provenance_html(self._findings[key]))
            return
        conn = open_ro(self._db_file)
        if conn is None:
            return
        try:
            cols, data = table_rows(conn, key)
        finally:
            conn.close()
        self.rows.setColumnCount(len(cols))
        self.rows.setHorizontalHeaderLabels(cols)
        self.rows.setRowCount(len(data))
        for r, row in enumerate(data):
            for c, v in enumerate(row):
                text = "" if v is None else str(v)
                self.rows.setItem(r, c, QTableWidgetItem(text[:300]))
