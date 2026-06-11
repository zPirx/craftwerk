"""Context files panel — the eviction engine made visible.

Lists every file the agent has loaded, with its status (active in context /
folded into a summary / evicted), token cost, read count, the agent's
context-aware rating (CAR) + reason, a knowledge-base finding flag, and per-row
evict / restore actions. The live-total line counts ACTIVE files only, so it
reconciles with the context token counter; folded/evicted rows remain visible
(full history) but greyed and excluded from the live total. Store-first: reads
session_store.loaded_files_in_context via the controller, overlays transient CAR.
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QTableWidget,
    QTableWidgetItem, QHeaderView, QSizePolicy, QApplication, QCheckBox,
)

_RATING_COLOR = {
    "important": "#3fb950",
    "keep_if_low": "#d29922",
    "discard": "#8b949e",
}
_STATUS_COLOR = {
    "active": "#3fb950",
    "folded": "#8b949e",
    "evicted": "#6e7681",
    "reading": "#58a6ff",
}


class _NumItem(QTableWidgetItem):
    """Table item that sorts numerically by a stored value, not by string."""
    def __init__(self, value, text=None):
        super().__init__(text if text is not None else str(value))
        self._v = value

    def __lt__(self, other):
        try:
            return self._v < other._v
        except Exception:
            return super().__lt__(other)


class ActiveFilesPanel(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._c = controller
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        top = QHBoxLayout()
        self._total = QLabel("0 files \u00b7 0 tokens active")
        self._total.setStyleSheet("color: #8b949e; font-size: 11px;")
        link = ("QPushButton { background: transparent; color: #79c0ff; "
                "font-size: 11px; border: none; padding: 2px 6px; } "
                "QPushButton:hover { color: #a5d6ff; }")
        btn_copy = QPushButton("copy")
        btn_copy.setToolTip("Copy the table (the lists, not the file contents).")
        btn_copy.setStyleSheet(link)
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.clicked.connect(self._copy)
        btn_refresh = QPushButton("refresh")
        btn_refresh.setStyleSheet(link)
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(self._total)
        top.addStretch()
        # patch125: full-path toggle (default OFF -> show basename).
        self._cfg = self._cfg_store()
        self._cb_fullpath = QCheckBox("full path")
        self._cb_fullpath.setStyleSheet(
            "QCheckBox { color: #8b949e; font-size: 11px; spacing: 4px; }"
            " QCheckBox:hover { color: #d4d4d4; }")
        self._cb_fullpath.setChecked(bool(self._cfg.get(
            "ctxfiles_full_path", False)) if self._cfg else False)
        self._cb_fullpath.toggled.connect(self._on_fullpath_toggled)
        top.addWidget(self._cb_fullpath)
        top.addWidget(btn_copy)
        top.addWidget(btn_refresh)
        lay.addLayout(top)

        self._cols = ["file", "status", "tokens", "reads", "rating",
                      "kb finding", ""]
        self._table = QTableWidget(0, len(self._cols))
        self._table.setHorizontalHeaderLabels(self._cols)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(20)  # patch470: inspector density
        self._table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)  # patch471: cellWidget sizeHint must not win
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setSortingEnabled(False)  # patch472: Python-side sort (Qt sort scrambles section spans)
        self._table.setShowGrid(False)  # patch469: inspector-style, no grid
        self._table.setStyleSheet(
            "QTableWidget { background: #0d1117; color: #c9d1d9; "
            "gridline-color: #21262d; font-size: 11px; border: none; } "
            "QTableWidget::item { padding: 1px 4px; border: none; } "
            "QHeaderView::section { background: #161b22; color: #8b949e; "
            "border: none; padding: 3px 6px; font-size: 10px; }")
        hh = self._table.horizontalHeader()
        # patch125: Interactive = user-draggable. Data columns drag
        # freely; only the trailing action column auto-sizes.
        hh.setStretchLastSection(False)
        for col in range(len(self._cols) - 1):
            hh.setSectionResizeMode(col, QHeaderView.Interactive)
        hh.setSectionResizeMode(
            len(self._cols) - 1, QHeaderView.ResizeToContents)
        # patch472: header-click sorting (Python-side), state persisted.
        hh.setSectionsClickable(True)
        hh.sectionClicked.connect(self._on_sort_click)
        try:
            self._sort_col = (self._cfg or {}).get("ctxfiles_sort_col", 1)
            self._sort_desc = bool((self._cfg or {}).get("ctxfiles_sort_desc", False))
        except Exception:
            self._sort_col, self._sort_desc = 1, False
        # patch470: right-click (table or header) -> toggle optional columns; persisted.
        self._optional_cols = {2: "tokens", 3: "reads", 4: "rating", 5: "kb finding"}
        try:
            _hidden = set((self._cfg or {}).get("ctxfiles_hidden_cols", []))
        except Exception:
            _hidden = set()
        for _ci, _cn in self._optional_cols.items():
            if _cn in _hidden:
                self._table.setColumnHidden(_ci, True)
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._col_menu)
        self._table.cellClicked.connect(self._on_cell_clicked)  # patch473: section fold
        hh.setContextMenuPolicy(Qt.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._col_menu)
        self._table.setColumnWidth(0, 320)  # initial file-col width
        # patch128: persist + restore column widths.
        try:
            _w = (self._cfg or {}).get("ctxfiles_col_widths") \
                if self._cfg else None
            if isinstance(_w, list):
                for _i, _px in enumerate(_w):
                    if _i < len(self._cols) and int(_px) > 0:
                        self._table.setColumnWidth(_i, int(_px))
        except Exception:
            pass
        # patch181: restore + persist sort col/order (mirrors col-width store).
        try:
            from PySide6.QtCore import Qt as _Qt181
            self._sort_col = int((self._cfg or {}).get("ctxfiles_sort_col", 1))
            self._sort_desc = bool((self._cfg or {}).get("ctxfiles_sort_desc", False))
            self._table.sortItems(
                self._sort_col, _Qt181.SortOrder.DescendingOrder if self._sort_desc
                else _Qt181.SortOrder.AscendingOrder)
            self._table.horizontalHeader().sortIndicatorChanged.connect(
                self._persist_sort)
        except Exception:
            pass
        hh.sectionResized.connect(self._on_section_resized)
        self._table.cellDoubleClicked.connect(self._on_dbl)
        lay.addWidget(self._table, 1)

    def _cfg_store(self):
        """app_config via the controller's window (passed-in dep,
        not a window() climb). None if unavailable (headless)."""
        try:
            w = getattr(self._c, "window", None)
            ac = getattr(w, "app_config", None)
            return getattr(ac, "settings", None)
        except Exception:
            return None

    def _on_fullpath_toggled(self, v):
        if self._cfg is not None:
            try:
                self._cfg["ctxfiles_full_path"] = bool(v)
                w = getattr(self._c, "window", None)
                ac = getattr(w, "app_config", None)
                if ac and hasattr(ac, "save"):
                    ac.save()
            except Exception:
                pass
        self.refresh()

    def refresh(self):
        try:
            rows = self._c.active_files_rows()
        except Exception:
            rows = []
        # patch194c: live-read overlay. If a read is in flight, mark its row
        # 'reading' (or inject a synthetic row when the bytes haven't persisted
        # yet) and float it to the top. Memory-only; vanishes on stop/restart.
        try:
            _reading = self._c.reading_path()
        except Exception:
            _reading = None
        if _reading:
            _hit = next((x for x in rows if x.get("path") == _reading), None)
            if _hit is not None:
                _hit["status"] = "reading"
            else:
                rows = [{"path": _reading, "status": "reading", "tokens": 0,
                         "orig_tokens": 0, "reads": 0, "has_finding": False}] + rows
            rows = sorted(rows, key=lambda x: 0 if x.get("status") == "reading" else 1)
        self._table.setRowCount(0)
        active_tok = 0
        active_count = 0
        # patch472: two sections - Active (incl. reading) and Folded (the rest).
        _act = [x for x in rows if x.get("status") in ("active", "reading")]
        _rest = [x for x in rows if x.get("status") not in ("active", "reading")]
        _keys = {0: lambda x: x.get("path", ""), 1: lambda x: x.get("status", ""),
                 2: lambda x: int(x.get("tokens", 0) or 0),
                 3: lambda x: int(x.get("reads", 0) or 0)}
        _sc = getattr(self, "_sort_col", 1)
        if _sc in _keys:
            _act.sort(key=_keys[_sc], reverse=bool(getattr(self, "_sort_desc", False)))
            _rest.sort(key=_keys[_sc], reverse=bool(getattr(self, "_sort_desc", False)))
        def _section(name, count, color):
            sr = self._table.rowCount()
            self._table.insertRow(sr)
            _arr = "\u25b8" if name in _coll else "\u25be"
            si = QTableWidgetItem(f"{_arr} {name} ({count})")
            si.setFlags(Qt.ItemFlag.ItemIsEnabled)
            si.setForeground(QColor(color))
            si.setBackground(QColor("#161b22"))
            self._table.setItem(sr, 0, si)
            for c in range(1, len(self._cols)):
                pad = QTableWidgetItem("")
                pad.setFlags(Qt.ItemFlag.NoItemFlags)
                pad.setBackground(QColor("#161b22"))
                self._table.setItem(sr, c, pad)
            self._table.setSpan(sr, 0, 1, len(self._cols))
        _coll = set((self._cfg or {}).get("ctxfiles_collapsed", []) if self._cfg else [])
        self._sec_meta = {0: ("Active", len(_act)),
                          len(_act) + 1: ("Folded", len(_rest))}
        _section("Active", len(_act), "#3fb950")
        rows = _act + [{"__section__": ("Folded", len(_rest), "#8b949e")}] + _rest
        for rec in rows:
            if "__section__" in rec:
                _section(*rec["__section__"])
                continue
            r = self._table.rowCount()
            self._table.insertRow(r)
            path = rec.get("path", "")
            status = rec.get("status", "active")
            live_tok = int(rec.get("tokens", 0) or 0)
            orig_tok = int(rec.get("orig_tokens", live_tok) or 0)
            if status == "active":
                active_tok += live_tok
                active_count += 1
            shown_tok = live_tok if status == "active" else orig_tok

            # patch125: show basename unless 'full path' is checked;
            # tooltip always carries the full path.
            _full = bool(self._cb_fullpath.isChecked()) \
                if hasattr(self, "_cb_fullpath") else False
            _disp = path if _full else Path(path).name
            name = QTableWidgetItem(_disp)
            name.setToolTip(path)
            if status != "active":
                name.setForeground(QColor("#6e7681"))
            self._table.setItem(r, 0, name)

            st = QTableWidgetItem(status)
            st.setForeground(QColor(_STATUS_COLOR.get(status, "#8b949e")))
            self._table.setItem(r, 1, st)

            self._table.setItem(r, 2, _NumItem(shown_tok, f"{shown_tok:,}"))
            self._table.setItem(r, 3, _NumItem(int(rec.get("reads", 0)),
                                               str(rec.get("reads", 0))))

            car = rec.get("car") or {}
            rating = car.get("rating", "")
            ritem = QTableWidgetItem(rating)
            if rating in _RATING_COLOR:
                ritem.setForeground(QColor(_RATING_COLOR[rating]))
            if car.get("reason"):
                ritem.setToolTip(car["reason"])
            self._table.setItem(r, 4, ritem)
            self._table.setItem(r, 5, QTableWidgetItem(
                "\u2713" if rec.get("has_finding") else ""))

            evicted = (status == "evicted")
            btn = QPushButton("restore" if evicted else "\u00d7")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedWidth(54 if evicted else 22)
            btn.setFixedHeight(18)  # patch471
            btn.setStyleSheet(
                "QPushButton { background: transparent; color: #8b949e; "
                "border: none; font-size: 11px; padding: 0 6px; } "
                "QPushButton:hover { color: #f85149; }")
            if evicted:
                btn.setToolTip("Restore this file's evicted bytes into context.")
                btn.clicked.connect(lambda _=False, p=path: self._reload(p))
            else:
                btn.setToolTip("Evict this file's bytes (reclaim tokens; recoverable).")
                btn.clicked.connect(lambda _=False, p=path: self._unload(p))
            # patch130: refresh (re-read) button beside the action button.
            refresh_btn = QPushButton("\u21bb")
            refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            refresh_btn.setFixedWidth(22)
            refresh_btn.setFixedHeight(18)  # patch471
            refresh_btn.setToolTip(
                "Re-read this file from disk (replaces the in-context copy "
                "with current bytes; the old copy is kept, recoverable).")
            refresh_btn.setStyleSheet(
                "QPushButton { background: transparent; color: #8b949e; "
                "border: none; font-size: 11px; padding: 0 6px; } "
                "QPushButton:hover { color: #79c0ff; }")
            refresh_btn.clicked.connect(
                lambda _=False, p=path: self._refresh_file(p))
            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(0)
            cl.addWidget(refresh_btn)
            cl.addWidget(btn)
            cl.addStretch()
            self._table.setCellWidget(r, 6, cell)

        # patch472: Qt sorting stays OFF - order set Python-side above.
        # patch473: hide member rows of collapsed sections.
        for _hr, (_nm, _cnt) in self._sec_meta.items():
            _hide = _nm in _coll
            for _r in range(_hr + 1, _hr + 1 + _cnt):
                self._table.setRowHidden(_r, _hide)
        # patch108: total files, ACTIVE count in green, active tokens.
        self._total.setText(
            f"{self._table.rowCount()} files \u00b7 "
            f"<span style='color:#3fb950'>{active_count} active</span> \u00b7 "
            f"{active_tok:,} tokens")
        self._total.setTextFormat(Qt.RichText)

    def _on_cell_clicked(self, row, _col):
        meta = getattr(self, "_sec_meta", {})
        if row not in meta:
            return
        name = meta[row][0]
        try:
            coll = set((self._cfg or {}).get("ctxfiles_collapsed", []) if self._cfg else [])
            if name in coll:
                coll.discard(name)
            else:
                coll.add(name)
            if self._cfg is not None:
                self._cfg["ctxfiles_collapsed"] = sorted(coll)
                w = getattr(self._c, "window", None)
                ac = getattr(w, "app_config", None)
                if ac and hasattr(ac, "save"):
                    ac.save()
        except Exception:
            pass
        self.refresh()

    def _on_sort_click(self, col):
        if col >= len(self._cols) - 1:
            return  # action column
        if getattr(self, "_sort_col", None) == col:
            self._sort_desc = not getattr(self, "_sort_desc", False)
        else:
            self._sort_col, self._sort_desc = col, False
        try:
            if self._cfg is not None:
                self._cfg["ctxfiles_sort_col"] = self._sort_col
                self._cfg["ctxfiles_sort_desc"] = self._sort_desc
                w = getattr(self._c, "window", None)
                ac = getattr(w, "app_config", None)
                if ac and hasattr(ac, "save"):
                    ac.save()
        except Exception:
            pass
        self.refresh()

    def _col_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; "
                        "border: 1px solid #2d2d2d;")
        for ci, cn in self._optional_cols.items():
            a = m.addAction(cn)
            a.setCheckable(True)
            a.setChecked(not self._table.isColumnHidden(ci))
            a.toggled.connect(lambda on, c=ci: self._toggle_col(c, on))
        m.exec(self.sender().mapToGlobal(pos) if self.sender() else
               self._table.mapToGlobal(pos))

    def _toggle_col(self, ci, on):
        self._table.setColumnHidden(ci, not on)
        try:
            hidden = [cn for c, cn in self._optional_cols.items()
                      if self._table.isColumnHidden(c)]
            if self._cfg is not None:
                self._cfg["ctxfiles_hidden_cols"] = hidden
                w = getattr(self._c, "window", None)
                ac = getattr(w, "app_config", None)
                if ac and hasattr(ac, "save"):
                    ac.save()
        except Exception:
            pass

    def _copy(self):
        cols = self._cols[:-1]  # drop the action column
        lines = ["\t".join(cols)]
        for r in range(self._table.rowCount()):
            cells = []
            for cidx in range(len(cols)):
                it = self._table.item(r, cidx)
                cells.append(it.text() if it else "")
            lines.append("\t".join(cells))
        QApplication.clipboard().setText("\n".join(lines))

    def _on_dbl(self, row, col):
        try:
            it = self._table.item(row, 0)
            # full path is on the tooltip (patch125), display may be basename
            path = (it.toolTip() if it else "") or (it.text() if it else "")
            if path and hasattr(self._c, "open_file_in_editor"):
                self._c.open_file_in_editor(path)
        except Exception:
            pass

    def _persist_sort(self, col, order):
        from PySide6.QtCore import Qt as _Qt181b
        self._sort_col = int(col)
        self._sort_desc = (order == _Qt181b.SortOrder.DescendingOrder)
        if self._cfg is None:
            return
        try:
            self._cfg["ctxfiles_sort_col"] = self._sort_col
            self._cfg["ctxfiles_sort_desc"] = self._sort_desc
            w = getattr(self._c, "window", None)
            ac = getattr(w, "app_config", None)
            if ac and hasattr(ac, "save"):
                ac.save()
        except Exception:
            pass

    def _on_section_resized(self, *_a):
        if self._cfg is None:
            return
        try:
            widths = [self._table.columnWidth(i)
                      for i in range(len(self._cols))]
            self._cfg["ctxfiles_col_widths"] = widths
            w = getattr(self._c, "window", None)
            ac = getattr(w, "app_config", None)
            if ac and hasattr(ac, "save"):
                ac.save()
        except Exception:
            pass

    def _reload(self, path):
        if hasattr(self._c, "reload_file_manual"):
            self._c.reload_file_manual(path)
        self.refresh()

    def _unload(self, path):
        if hasattr(self._c, "unload_file_manual"):
            self._c.unload_file_manual(path)
        self.refresh()

    def _refresh_file(self, path):
        if hasattr(self._c, "refresh_file_manual"):
            self._c.refresh_file_manual(path)
        self.refresh()

    def _evict(self, path):
        try:
            self._c.evict_file_manual(path)
        except Exception:
            pass
        self.refresh()

    def _restore(self, path):
        try:
            self._c.restore_file_manual(path)
        except Exception:
            pass
        self.refresh()
