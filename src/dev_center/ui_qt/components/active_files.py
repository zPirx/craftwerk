from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QTreeWidget,
    QTreeWidgetItem, QHeaderView, QSizePolicy, QApplication, QCheckBox,
)
from dev_center.ui_qt.shared import theme  # patch485: ONE theming home

_RATING_COLOR = {
    "important": theme.GOOD,
    "keep_if_low": "#d29922",
    "discard": theme.FG_MUTE,
}
_STATUS_COLOR = {
    "active": theme.GOOD,
    "folded": theme.FG_MUTE,
    "evicted": theme.FG_FAINT,
    "reading": theme.LINK,
}


class ActiveFilesPanel(QWidget):
    """patch485: QTreeWidget rebuild (probe484: 18px rows; cellWidget floor dead).
    Sections = parent items; Qt sort engine OFF (Python-side, 472); all 470-473
    persistence keys unchanged."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._c = controller
        self._building = False  # guard: programmatic expand must not persist
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        top = QHBoxLayout()
        self._total = QLabel("0 files \u00b7 0 tokens active")
        self._total.setStyleSheet("color: %s; font-size: 11px;" % theme.FG_MUTE)
        self._cfg = self._cfg_store()
        self._cb_fullpath = QCheckBox("full path")
        self._cb_fullpath.setStyleSheet(
            "QCheckBox { color: %s; font-size: 11px; spacing: 4px; }"
            " QCheckBox:hover { color: #d4d4d4; }" % theme.FG_MUTE)
        self._cb_fullpath.setChecked(bool(self._cfg.get(
            "ctxfiles_full_path", False)) if self._cfg else False)
        self._cb_fullpath.toggled.connect(self._on_fullpath_toggled)
        # patch490: stale legend + batch re-read (stale rows only)
        self._stale_lbl = QLabel("")
        self._stale_lbl.setStyleSheet("color: #e0af68; font-size: 11px;")
        self._stale_lbl.setToolTip("Files whose in-context copy differs from disk.")
        self._stale_lbl.setVisible(False)
        btn_reread_all = theme.link_button("re-read all", color=theme.LINK_ALT, px=11)
        btn_reread_all.setToolTip("Re-read only files marked stale from disk.")
        btn_reread_all.clicked.connect(self._reread_all_stale)
        top.addWidget(self._total)
        top.addStretch()
        top.addWidget(self._stale_lbl)
        top.addWidget(btn_reread_all)
        top.addWidget(self._cb_fullpath)
        lay.addLayout(top)

        self._cols = ["file", "status", "tokens", "reads", "rating",
                      "kb finding", "re-read", "evict"]  # patch486: dedicated action cols (541b: remove -> evict)
        self._tree = QTreeWidget()
        self._tree.setColumnCount(len(self._cols))
        self._tree.setHeaderLabels(self._cols)
        self._tree.setIndentation(12)
        self._tree.setEditTriggers(QTreeWidget.NoEditTriggers)
        self._tree.setSelectionBehavior(QTreeWidget.SelectRows)
        self._tree.setSortingEnabled(False)  # patch472 convention: Python-side
        self._tree.setStyleSheet(theme.tree_qss(11) +
                                 "QTreeWidget { border: 1px solid %s; }" % theme.HAIRLINE)
        hh = self._tree.header()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setStretchLastSection(False)
        for col in range(len(self._cols) - 2):
            hh.setSectionResizeMode(col, QHeaderView.Interactive)
        hh.setSectionResizeMode(len(self._cols) - 2, QHeaderView.Interactive)  # patch486b: user-resizable
        hh.setSectionResizeMode(len(self._cols) - 1, QHeaderView.Interactive)  # patch486b
        hh.setSectionsClickable(True)
        hh.sectionClicked.connect(self._on_sort_click)
        try:
            self._sort_col = int((self._cfg or {}).get("ctxfiles_sort_col", 1))
            self._sort_desc = bool((self._cfg or {}).get("ctxfiles_sort_desc", False))
        except Exception:
            self._sort_col, self._sort_desc = 1, False
        self._optional_cols = {2: "tokens", 3: "reads", 4: "rating", 5: "kb finding", 6: "re-read"}  # patch492
        try:
            _hidden = set((self._cfg or {}).get("ctxfiles_hidden_cols", []))
        except Exception:
            _hidden = set()
        for _ci, _cn in self._optional_cols.items():
            if _cn in _hidden:
                self._tree.setColumnHidden(_ci, True)
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._col_menu)
        hh.setContextMenuPolicy(Qt.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._col_menu)
        self._tree.setColumnWidth(0, 320)
        try:
            _w = (self._cfg or {}).get("ctxfiles_col_widths") if self._cfg else None
            if isinstance(_w, list):
                for _i, _px in enumerate(_w):
                    if _i < len(self._cols) and int(_px) > 0:
                        self._tree.setColumnWidth(_i, int(_px))
        except Exception:
            pass
        hh.sectionResized.connect(self._on_section_resized)
        self._tree.itemDoubleClicked.connect(self._on_dbl)
        self._tree.itemExpanded.connect(lambda it: self._on_fold(it, False))
        self._tree.itemCollapsed.connect(lambda it: self._on_fold(it, True))
        lay.addWidget(self._tree, 1)

    def _cfg_store(self):
        try:
            w = getattr(self._c, "window", None)
            ac = getattr(w, "app_config", None)
            return getattr(ac, "settings", None)
        except Exception:
            return None

    def _save_cfg(self):
        try:
            w = getattr(self._c, "window", None)
            ac = getattr(w, "app_config", None)
            if ac and hasattr(ac, "save"):
                ac.save()
        except Exception:
            pass

    def _on_fullpath_toggled(self, v):
        if self._cfg is not None:
            self._cfg["ctxfiles_full_path"] = bool(v)
            self._save_cfg()
        self.refresh()

    def _header_labels(self):
        # patch485: glyph-arrow sort convention (479/481) in the template
        out = []
        for i, c in enumerate(self._cols):
            out.append(theme.sort_label(c, i == getattr(self, "_sort_col", -1),
                                        getattr(self, "_sort_desc", False)) if c else c)
        return out

    def refresh(self, rows=None):
        if rows is None:  # patch555: precomputed rows arrive off-thread
            try:
                rows = self._c.active_files_rows()
            except Exception:
                rows = []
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

        _act = [x for x in rows if x.get("status") in ("active", "reading")]
        _rest = [x for x in rows if x.get("status") not in ("active", "reading")]
        _full = bool(self._cb_fullpath.isChecked())
        _keys = {0: lambda x: (x.get("path", "") if _full
                               else Path(x.get("path", "")).name).lower(),
                 1: lambda x: x.get("status", ""),
                 2: lambda x: int(x.get("tokens", 0) or 0),
                 3: lambda x: int(x.get("reads", 0) or 0),
                 4: lambda x: (x.get("car") or {}).get("rating", ""),
                 5: lambda x: bool(x.get("has_finding"))}
        _sc = getattr(self, "_sort_col", 1)
        if _sc in _keys:
            _act.sort(key=_keys[_sc], reverse=bool(getattr(self, "_sort_desc", False)))
            _rest.sort(key=_keys[_sc], reverse=bool(getattr(self, "_sort_desc", False)))

        desired = (("Active", theme.GOOD, _act), ("Folded", theme.section_color(), _rest))
        _cols_sig = tuple(self._header_labels())
        _paths = {x.get("path") for x in _act + _rest}
        fast = (getattr(self, "_sig549", None) == (_cols_sig, _full)
                and getattr(self, "_paths549", None) == _paths
                and self._tree.topLevelItemCount() == len(desired))

        self._building = True
        self._tree.setUpdatesEnabled(False)  # patch548/549: paint fence (s16)
        try:
            import time as _t550
            _s550 = _t550.monotonic()
            ok = self._sync549(desired, _full) if fast else False
            if not ok:
                self._rebuild549(desired, _full)
            print("[SYNC-PROBE550] fast=%s ok=%s %s %.0fms" % (fast, ok,
                  "" if fast else "(sig=%s paths=%s top=%s)" % (
                      getattr(self, "_sig549", None) == (_cols_sig, _full),
                      getattr(self, "_paths549", None) == _paths,
                      self._tree.topLevelItemCount()),
                  (_t550.monotonic() - _s550) * 1000))
        finally:
            self._building = False
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self._tree.setUpdatesEnabled(True))
        self._sig549 = (_cols_sig, _full)
        self._paths549 = _paths

        active_tok = sum(int(x.get("tokens", 0) or 0) for x in rows
                         if x.get("status") == "active")
        active_count = sum(1 for x in rows if x.get("status") == "active")
        self._total.setText(
            f"{len(_act) + len(_rest)} files \u00b7 "
            f"<span style='color:{theme.GOOD}'>{active_count} active</span> \u00b7 "
            f"{active_tok:,} tokens")
        self._total.setTextFormat(Qt.RichText)
        _n_stale = sum(1 for x in (_act + _rest) if x.get("stale"))  # patch490
        self._stale_lbl.setText("%d stale" % _n_stale)  # patch492: glyph off
        self._stale_lbl.setVisible(_n_stale > 0)

    # --- patch549: row factory / styler / button attach (one algorithm, two builders) ---
    def _style549(self, it, rec, _full):
        path = rec.get("path", "")
        status = rec.get("status", "active")
        live_tok = int(rec.get("tokens", 0) or 0)
        orig_tok = int(rec.get("orig_tokens", live_tok) or 0)
        shown_tok = live_tok if status == "active" else orig_tok
        car = rec.get("car") or {}
        rating = car.get("rating", "")
        it.setText(0, path if _full else Path(path).name)
        it.setText(1, status)
        it.setText(2, f"{shown_tok:,}")
        it.setText(3, str(rec.get("reads", 0)))
        it.setText(4, rating)
        it.setText(5, "\u2713" if rec.get("has_finding") else "")
        it.setToolTip(0, path)
        _R = Qt.ItemDataRole.ForegroundRole
        it.setData(0, _R, QColor(theme.FG_FAINT) if status != "active" else None)
        if rec.get("stale"):  # patch490: amber wins
            it.setForeground(1, QColor("#e0af68"))
            it.setToolTip(1, "Differs from disk - re-read to refresh.")
        else:
            it.setForeground(1, QColor(_STATUS_COLOR.get(status, theme.FG_MUTE)))
            it.setToolTip(1, "")
        it.setData(4, _R, QColor(_RATING_COLOR[rating]) if rating in _RATING_COLOR else None)
        it.setToolTip(4, car.get("reason") or "")

    def _attach549(self, it, rec):
        path = rec.get("path", "")
        evicted = (rec.get("status") == "evicted")
        btn = theme.link_button("\u21ba" if evicted else "\u00d7",
                                color=("#3fb950" if evicted else "#f85149"), px=11)  # 543b
        if evicted:
            btn.setToolTip("Restore this file's evicted bytes into context.")
            btn.clicked.connect(lambda _=False, p=path: self._reload(p))
        else:
            btn.setToolTip("Evict this file's bytes (reclaim tokens; recoverable).")
            btn.clicked.connect(lambda _=False, p=path: self._unload(p))
        rb = theme.link_button("\u21bb", color=theme.FG_MUTE, px=11)
        rb.setToolTip("Re-read this file from disk (replaces the in-context "
                      "copy with current bytes; the old copy is kept, recoverable).")
        rb.clicked.connect(lambda _=False, p=path: self._refresh_file(p))
        self._tree.setItemWidget(it, 6, rb)   # patch486: own column
        self._tree.setItemWidget(it, 7, btn)  # patch486: own column
        if not hasattr(self, "_btnstat549"):
            self._btnstat549 = {}
        self._btnstat549[path] = evicted

    def _sync549(self, desired, _full):
        """In-place update; returns False -> caller does the full rebuild."""
        _UR = Qt.ItemDataRole.UserRole
        for idx, (sec_name, _color, recs) in enumerate(desired):
            sec = self._tree.topLevelItem(idx)
            tag = sec.data(0, _UR) if sec is not None else None
            if not tag or tag[1] != sec_name:
                return False
            sec.setText(0, f"{sec_name} ({len(recs)})")
            wantset = {r.get("path") for r in recs}
            i = 0
            while i < sec.childCount():  # drop rows that left this section
                p = (sec.child(i).data(0, _UR) or (None, None))[1]
                if p not in wantset:
                    sec.takeChild(i)
                else:
                    i += 1
            for j, rec in enumerate(recs):
                p = rec.get("path")
                ch = sec.child(j) if j < sec.childCount() else None
                cp = (ch.data(0, _UR) or (None, None))[1] if ch is not None else None
                if cp == p:
                    self._style549(ch, rec, _full)
                    if getattr(self, "_btnstat549", {}).get(p) != (rec.get("status") == "evicted"):
                        self._attach549(ch, rec)
                else:
                    if any(((sec.child(k).data(0, _UR) or (0, 0))[1] == p)
                           for k in range(j, sec.childCount())):
                        print("[SYNC-PROBE550] reorder bail at %s in %s" % (p, sec_name))
                        return False  # in-section reorder -> full rebuild
                    it = QTreeWidgetItem()
                    it.setData(0, _UR, ("__row__", p))
                    sec.insertChild(j, it)
                    self._style549(it, rec, _full)
                    self._attach549(it, rec)
            while sec.childCount() > len(recs):
                sec.takeChild(sec.childCount() - 1)
        return True

    def _rebuild549(self, desired, _full):
        self._tree.clear()
        self._tree.setHeaderLabels(self._header_labels())
        _coll = set((self._cfg or {}).get("ctxfiles_collapsed", []) if self._cfg else [])
        for sec_name, sec_color, recs in desired:
            sec = QTreeWidgetItem([f"{sec_name} ({len(recs)})"] + [""] * (len(self._cols) - 1))
            sec.setFlags(Qt.ItemFlag.ItemIsEnabled)
            sec.setForeground(0, QColor(sec_color))  # patch486: no bg fill
            sec.setData(0, Qt.ItemDataRole.UserRole, ("__section__", sec_name))
            self._tree.addTopLevelItem(sec)
            for rec in recs:
                it = QTreeWidgetItem()
                it.setData(0, Qt.ItemDataRole.UserRole, ("__row__", rec.get("path", "")))
                sec.addChild(it)
                self._style549(it, rec, _full)
                # action cell - re-set EVERY rebuild (probe484: widgets drop on rebuild)
                self._attach549(it, rec)
            sec.setExpanded(sec_name not in _coll)

    def _reread_all_stale(self):  # patch490: stateless (s16 - no persistence)
        c = getattr(self, "_c", None)
        if c is not None and hasattr(c, "reread_stale_files"):
            c.reread_stale_files()

    def _on_fold(self, item, collapsed):
        if self._building:
            return
        tag = item.data(0, Qt.ItemDataRole.UserRole)
        if not (isinstance(tag, tuple) and tag and tag[0] == "__section__"):
            return
        name = tag[1]
        coll = set((self._cfg or {}).get("ctxfiles_collapsed", []) if self._cfg else [])
        (coll.add if collapsed else coll.discard)(name)
        if self._cfg is not None:
            self._cfg["ctxfiles_collapsed"] = sorted(coll)
            self._save_cfg()

    def _on_sort_click(self, col):
        if col >= len(self._cols) - 2:
            return  # patch486: action columns not sortable
        if getattr(self, "_sort_col", None) == col:
            self._sort_desc = not getattr(self, "_sort_desc", False)
        else:
            self._sort_col, self._sort_desc = col, (col in (2, 3, 5))  # patch492: numeric default high->low
        if self._cfg is not None:
            self._cfg["ctxfiles_sort_col"] = self._sort_col
            self._cfg["ctxfiles_sort_desc"] = self._sort_desc
            self._save_cfg()
        self.refresh()

    def _col_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; "
                        "border: 1px solid %s;" % theme.HAIRLINE)
        for ci, cn in self._optional_cols.items():
            a = m.addAction(cn)
            a.setCheckable(True)
            a.setChecked(not self._tree.isColumnHidden(ci))
            a.toggled.connect(lambda on, c=ci: self._toggle_col(c, on))
        m.addSeparator()  # patch492: one-shot layout helpers (theming spec item 6)
        m.addAction("fit columns to content").triggered.connect(self._fit_cols)
        m.addAction("stretch to panel width").triggered.connect(self._stretch_cols)
        m.exec(self.sender().mapToGlobal(pos) if self.sender() else
               self._tree.mapToGlobal(pos))

    def _toggle_col(self, ci, on):
        self._tree.setColumnHidden(ci, not on)
        hidden = [cn for c, cn in self._optional_cols.items()
                  if self._tree.isColumnHidden(c)]
        if self._cfg is not None:
            self._cfg["ctxfiles_hidden_cols"] = hidden
            self._save_cfg()

    def _fit_cols(self):  # patch492: one-shot, never a mode
        for i in range(len(self._cols)):
            if not self._tree.isColumnHidden(i):
                self._tree.resizeColumnToContents(i)

    def _stretch_cols(self):  # patch492: one-shot proportional stretch
        vis = [i for i in range(len(self._cols)) if not self._tree.isColumnHidden(i)]
        if not vis:
            return
        avail = max(200, self._tree.viewport().width() - 4)
        cur = [max(24, self._tree.columnWidth(i)) for i in vis]
        total = sum(cur) or 1
        for i, w in zip(vis, cur):
            self._tree.setColumnWidth(i, int(avail * w / total))

    def _copy(self):
        cols = self._cols[:-2]  # patch486
        lines = ["\t".join(cols)]
        for si in range(self._tree.topLevelItemCount()):
            sec = self._tree.topLevelItem(si)
            lines.append(sec.text(0))
            for ki in range(sec.childCount()):
                k = sec.child(ki)
                lines.append("\t".join(k.text(c) for c in range(len(cols))))
        QApplication.clipboard().setText("\n".join(lines))

    def _on_dbl(self, item, _col):
        try:
            tag = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(tag, tuple) and tag and tag[0] == "__section__":
                return
            path = item.toolTip(0) or item.text(0)
            if path and hasattr(self._c, "open_file_in_editor"):
                self._c.open_file_in_editor(path)
        except Exception:
            pass

    def _on_section_resized(self, *_a):
        if self._cfg is None:
            return
        try:
            widths = [self._tree.columnWidth(i) for i in range(len(self._cols))]
            self._cfg["ctxfiles_col_widths"] = widths
            self._save_cfg()
        except Exception:
            pass

    def _reload(self, path):
        import time as _tc; print("[CHAIN558c] %.3f click_ENTER" % (_tc.monotonic() % 1000))
        if hasattr(self._c, "reload_file_manual"):
            self._c.reload_file_manual(path)  # controller refreshes (patch519)
        else:
            self.refresh()

    def _unload(self, path):
        if hasattr(self._c, "unload_file_manual"):
            self._c.unload_file_manual(path)  # controller refreshes (patch519)
        else:
            self.refresh()

    def _refresh_file(self, path):
        if hasattr(self._c, "refresh_file_manual"):
            self._c.refresh_file_manual(path)  # controller refreshes (patch519)
        else:
            self.refresh()

    def _evict(self, path):
        try:
            self._c.evict_file_manual(path)  # controller refreshes (517+519)
        except Exception:
            self.refresh()  # fallback only

    def _restore(self, path):
        try:
            self._c.restore_file_manual(path)  # controller refreshes (patch519)
        except Exception:
            self.refresh()  # fallback only
