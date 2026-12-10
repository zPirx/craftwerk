"""Token Inspector (patch238/238b/238c, A2) — a lens over context_manifest().

Read-only native-Qt projection via the controller (never the store directly —
mirrors SkillSpanPanel). Flat sections by source: Instructions (system/skills
baseline), Files (mirror of loaded_files_in_context — the active-file panel's
source; openable; state-flagged; shown as INFO), Skills (in_assembler turns
grouped by skill_span), Chat (remaining conversation turns), Compactions
(summaries). The reconciling TOTAL sums only manifest in_assembler tokens +
the same system/skills baseline the chat counter adds (delta-0 to
load_active_context, patch237b); file display-tokens are informational and do
NOT feed the total unless the bytes are live (an in_assembler tool_result).
File rows open in the editor on double-click. No polling, no toggle — refresh()
is driven from the controller's single token-counter event.
"""

from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTreeWidget,
    QTreeWidgetItem, QSizePolicy, QStyledItemDelegate,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from craftwerk.ui_qt.shared import theme

_LEVEL_COLOR = {1: theme.GOOD, 2: theme.ACCENT_PURPLE, 3: theme.WARN}
_MUTE = theme.FG_MUTE
_DIM = theme.FG_FAINT
_PATH_ROLE = Qt.ItemDataRole.UserRole + 1
_SEQ_ROLE = _PATH_ROLE + 1  # patch808
_HTML_ROLE = Qt.ItemDataRole.UserRole + 2


class _HtmlCol0Delegate(QStyledItemDelegate):
    """Render column 0 as rich text when the item carries _HTML_ROLE; else
    default. Lets a header color just its active-count substring green."""
    def paint(self, painter, option, index):
        html = index.data(_HTML_ROLE)
        if not html:
            return super().paint(painter, option, index)
        from PySide6.QtGui import QTextDocument
        from PySide6.QtWidgets import QStyle
        opt = option
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        doc = QTextDocument()
        doc.setDocumentMargin(0)
        doc.setDefaultFont(opt.font)
        doc.setDefaultStyleSheet(f'body, * {{ color: {theme.FG}; }}')
        doc.setHtml(f"<span style='color:{theme.FG}'>{html}</span>")
        from PySide6.QtWidgets import QStyle
        _m = opt.widget.style().pixelMetric(
            QStyle.PixelMetric.PM_FocusFrameHMargin, opt, opt.widget) + 1
        _tr = opt.widget.style().subElementRect(
            QStyle.SubElement.SE_ItemViewItemText, opt, opt.widget)
        doc.setTextWidth(_tr.width())
        painter.save()
        _dy = max(0, (_tr.height() - doc.size().height()) / 2)
        painter.translate(_tr.left() + 3, _tr.top() + _dy)
        doc.drawContents(painter)
        painter.restore()


def _fmt(n):
    try:
        n = int(n)
    except Exception:
        return "0"
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)


class TimeScrub(QWidget):
    """A slider over the session's seq showing the chat context exactly as the assembler built it at that instant
    (agentkern assemble_with_attribution as_of): raw turns before their fold, a summary before its rollup. Evictions
    and hides carry no seq, so they show as they are now."""

    def __init__(self, session_fn, parent=None):
        from PySide6.QtWidgets import QPlainTextEdit, QSlider
        super().__init__(parent)
        self._session_fn = session_fn
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 0)
        row = QHBoxLayout()
        self.toggle = QPushButton("\u25b8 time scrub")
        self.toggle.setCheckable(True)
        self.toggle.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.FG_MUTE}; "
                                  f"text-align: left; font-size: 11px; }}")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.label = QLabel("")
        self.label.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        row.addWidget(self.toggle)
        row.addWidget(self.slider, 1)
        row.addWidget(self.label)
        v.addLayout(row)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setStyleSheet(f"QPlainTextEdit {{ background: {theme.BG}; color: {theme.FG}; "
                                f"border: 1px solid {theme.HAIRLINE}; font-size: 11px; }}")
        v.addWidget(self.view, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.render_now)
        self.slider.valueChanged.connect(lambda *_: self._timer.start())
        self.toggle.toggled.connect(self._open)
        self._open(False)

    def _open(self, on):
        self.toggle.setText(("\u25be" if on else "\u25b8") + " time scrub")
        for w in (self.slider, self.label, self.view):
            w.setVisible(on)
        if on:
            self.reload()

    def seq_range(self):
        """(first, last) seq of the session's events, or None for an empty session."""
        from agentkern.store_db import connect
        c = connect()
        try:
            lo, hi = c.execute("SELECT MIN(seq), MAX(seq) FROM events WHERE session_id = ?",
                               (self._session_fn(),)).fetchone()
        finally:
            c.close()
        return None if lo is None else (int(lo), int(hi))

    def reload(self):
        """Re-read the seq range and show the newest instant."""
        rng = self.seq_range()
        if rng is None:
            self.label.setText("no turns yet")
            self.view.setPlainText("")
            return
        self.slider.blockSignals(True)
        self.slider.setRange(*rng)
        self.slider.setValue(rng[1])
        self.slider.blockSignals(False)
        self.render_now()

    def render_now(self):
        """Assemble the context as of the slider's seq and show it, one message per line."""
        from agentkern.store_compaction import assemble_with_attribution
        seq = self.slider.value()
        msgs, _attr = assemble_with_attribution(self._session_fn(), as_of=seq)
        lines, folds = [], 0
        for m in msgs:
            if getattr(m, "role", "") == "compaction":
                folds += 1
                lines.append(f"[summary of seq {m.covers_from_seq}-{m.covers_to_seq}] {m.summary}")
            else:
                text = " ".join(str(getattr(m, "content", "") or "").split())
                lines.append(f"[{getattr(m, 'seq', '?')}] {m.role}: {text[:400]}")
        now = " (now)" if seq == self.slider.maximum() else ""
        self.label.setText(f"as of seq {seq}{now} \u00b7 {len(msgs)} messages \u00b7 {folds} summaries")
        self.view.setPlainText("\n".join(lines))


class ContextLedger(QWidget):
    """r-064: per send, the prompt tokens the server took, how many it reused from its KV cache, how many it
    processed again, and the context changes since the previous send that caused it (agentkern prompt_ledger)."""

    COLUMNS = ["seq", "tokens in", "cache reused", "reprocessed", "cause"]

    def __init__(self, session_fn, parent=None, limit=200):
        from PySide6.QtWidgets import QTableWidget
        super().__init__(parent)
        self._session_fn, self._limit = session_fn, limit
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 0)
        row = QHBoxLayout()
        self.toggle = QPushButton("\u25b8 context ledger")
        self.toggle.setCheckable(True)
        self.toggle.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.FG_MUTE}; "
                                  f"text-align: left; font-size: 11px; }}")
        self.label = QLabel("")
        self.label.setStyleSheet(f"color: {theme.FG_MUTE}; font-size: 11px;")
        row.addWidget(self.toggle)
        row.addStretch(1)
        row.addWidget(self.label)
        v.addLayout(row)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setStyleSheet(f"QTableWidget {{ background: {theme.BG}; color: {theme.FG}; "
                                 f"border: 1px solid {theme.HAIRLINE}; font-size: 11px; }}")
        v.addWidget(self.table, 1)
        self.toggle.toggled.connect(self._open)
        self._open(False)

    def _open(self, on):
        self.toggle.setText(("\u25be" if on else "\u25b8") + " context ledger")
        for w in (self.label, self.table):
            w.setVisible(on)
        if on:
            self.reload()

    def reload(self):
        """Re-read the ledger, newest send first."""
        from PySide6.QtWidgets import QTableWidgetItem
        from agentkern.store_ledger import prompt_ledger
        rows = list(reversed(prompt_ledger(self._session_fn(), limit=self._limit)))
        self.table.setRowCount(len(rows))
        for r, x in enumerate(rows):
            cells = [str(x["seq"]), _fmt(x["total"]), _fmt(x["cache"]), _fmt(x["processed"]),
                     ", ".join(x["causes"]) or "\u2014"]
            for col, text in enumerate(cells):
                it = QTableWidgetItem(text)
                if col == 3 and x["total"] and x["processed"] > 0.3 * x["total"]:
                    it.setForeground(QColor(theme.WARN))
                self.table.setItem(r, col, it)
        paid = sum(x["processed"] for x in rows)
        took = sum(x["total"] for x in rows)
        self.label.setText(f"{len(rows)} sends \u00b7 {_fmt(paid)} of {_fmt(took)} tokens reprocessed"
                           if rows else "no sends recorded yet")


class TokenInspectorPanel(QWidget):
    """Mount via WorkshopPanel.add_section. refresh() pulls manifest + baseline
    + files from the controller and rebuilds the tree."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._c = controller
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        top = QHBoxLayout()
        self._total = QLabel("0 tokens")
        self._total.setStyleSheet(f'color: {theme.FG}; font-size: 13px; font-weight: 600;')
        self._split = QLabel("")
        self._split.setStyleSheet(f"color: {_MUTE}; font-size: 11px;")
        self._restore_total = QLabel("")
        self._restore_total.setStyleSheet(
            f'color: {theme.FG_BRIGHT}; font-size: 11px; font-weight: 700;')
        link = (f'QPushButton {{ background: transparent; color: {theme.LINK_ALT}; font-size: 11px; border: none; padding: 2px 6px; }} QPushButton:hover {{ color: {theme.HIGHLIGHT}; }}')
        btn_refresh = QPushButton("refresh")
        btn_refresh.setStyleSheet(link)
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(self._total)
        top.addSpacing(10)
        top.addWidget(self._split)
        top.addWidget(self._restore_total)
        top.addStretch()
        top.addWidget(btn_refresh)
        lay.addLayout(top)

        self._tree = QTreeWidget()
        # patch497: restore col removed (always empty pre-A3). Future options:
        # right-click menu entry OR a button enabled on folded-row select -
        # per-file restore likely belongs in the ctx-files panel anyway.
        self._tree.setColumnCount(3)
        self._tree.setHeaderLabels(["source", "tokens", "%"])
        self._tree.setStyleSheet(
            f'QTreeWidget {{ background: {theme.BG}; color: {theme.FG}; border: 1px solid {theme.HAIRLINE}; font-size: 12px; }}QHeaderView::section {{ background: {theme.BG_HEADER}; color: {theme.FG_MUTE}; border: none; padding: 4px; font-size: 11px; }}QTreeWidget::item {{ margin: 1px 0; }}')  # patch468: row breathing (456b pattern)
        self._tree.setColumnWidth(0, 300)
        self._tree.setColumnWidth(1, 70)
        from craftwerk.ui_qt.shared import column_mode
        column_mode.install_column_mode(self._tree, "token_inspector",
                                        lambda: getattr(getattr(self._c, "window", None), "app_config", None))
        self._tree.itemDoubleClicked.connect(self._on_double)
        self._sort_col = None      # None=default per-section order
        self._sort_desc = True
        self._tree.header().setSectionsClickable(True)
        self._tree.header().sectionClicked.connect(self._on_header_clicked)
        self._tree.setItemDelegateForColumn(0, _HtmlCol0Delegate(self._tree))
        lay.addWidget(self._tree, 1)
        # r-118: the context at any earlier seq, below the current-instant tree
        self.time_scrub = TimeScrub(lambda: getattr(self._c, "chat_session_id", "qt_session"), self)
        lay.addWidget(self.time_scrub)
        # r-064: what each send cost the server, and why
        self.ledger = ContextLedger(lambda: getattr(self._c, "chat_session_id", "qt_session"), self)
        lay.addWidget(self.ledger)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._persist_columns)
        self._restore_columns()
        self._tree.header().sectionResized.connect(
            lambda *_: self._save_timer.start())
        self._tree.itemExpanded.connect(lambda *_: self._save_timer.start())
        self._tree.itemCollapsed.connect(lambda *_: self._save_timer.start())

    def _restore_columns(self):
        try:
            cfg = self._c.window.app_config.settings
            widths = cfg.get("token_inspector_columns", []) or []
        except Exception:
            return
        for i, w in enumerate(widths):
            if i < self._tree.columnCount() and isinstance(w, int) and w > 0:
                self._tree.setColumnWidth(i, w)
        try:
            sc = cfg.get("token_inspector_sort")
            if sc and isinstance(sc, (list, tuple)) and len(sc) == 2:
                self._sort_col = sc[0]
                self._sort_desc = bool(sc[1])
                if self._sort_col is not None:
                    from PySide6.QtCore import Qt as _Q
                    self._tree.header().setSortIndicatorShown(True)
                    self._tree.header().setSortIndicator(
                        int(self._sort_col),
                        _Q.AscendingOrder if self._sort_desc else _Q.DescendingOrder)
        except Exception:
            pass

    def _persist_columns(self):
        try:
            ac = self._c.window.app_config
        except Exception:
            return
        widths = [self._tree.columnWidth(i)
                  for i in range(self._tree.columnCount())]
        try:
            ac.settings["token_inspector_columns"] = widths
            ac.settings["token_inspector_sort"] = [
                self._sort_col, bool(self._sort_desc)]
            _exp = []
            try:
                for _i in range(self._tree.topLevelItemCount()):
                    _it = self._tree.topLevelItem(_i)
                    if _it.isExpanded():
                        _exp.append(_it.text(0))
            except Exception:
                pass
            ac.settings["token_inspector_expanded"] = _exp
            ac.save()
        except Exception:
            pass

    def _on_double(self, item, _col):
        path = item.data(0, _PATH_ROLE)
        if path:
            try:
                self._c.open_file_in_editor(path)
            except Exception:
                pass
            return
        _sq = item.data(0, _SEQ_ROLE)  # patch808: jump chat to seq
        if _sq is None:
            return
        try:
            self._c.window.chat_panel.web_view.page().runJavaScript(
                f"if(window.jumpToSeq) jumpToSeq({int(_sq)});")
        except Exception:
            pass

    def _section(self, title, tokens, total, note="", head_color=None,
                 restore=None):
        pct = (f"{100.0 * tokens / total:.1f}%" if total else "")
        label = f"{title}  {note}".rstrip()
        sec = QTreeWidgetItem([label, _fmt(tokens), pct])
        sec.setForeground(0, QColor(head_color or theme.FG))
        self._tree.addTopLevelItem(sec)
        return sec

    def _row(self, parent, label, tokens, total, path=None, color=None,
             dim=False, restore=None, seq=None):
        pct = (f"{100.0 * tokens / total:.1f}%" if total else "")
        it = QTreeWidgetItem([str(label), _fmt(tokens), pct])
        it.setForeground(1, QColor(_DIM if dim else _MUTE))
        it.setForeground(2, QColor(_DIM if dim else _MUTE))
        if color:
            it.setForeground(0, QColor(color))
        elif dim:
            it.setForeground(0, QColor(_DIM))
        if path:
            it.setData(0, _PATH_ROLE, path)
        if seq is not None:
            it.setData(0, _SEQ_ROLE, seq)  # patch808
        parent.addChild(it)
        return it

    def select_seq(self, seq):
        # 1054: reverse of patch808 - find the row carrying this seq, raise + select
        try:
            it = None
            tree = self.tree if hasattr(self, "tree") else None
            if tree is None:
                for _t in self.findChildren(type(self).__mro__[0], ""):
                    break
            from PySide6.QtWidgets import QTreeWidgetItemIterator, QTreeWidget
            tw = self.findChild(QTreeWidget)
            if tw is None:
                return
            itr = QTreeWidgetItemIterator(tw)
            while itr.value():
                if itr.value().data(0, _SEQ_ROLE) == int(seq):
                    it = itr.value(); break
                itr += 1
            if it is None:
                return
            # raise the hosting Workshop section/panel chain
            w = self
            while w is not None:
                if hasattr(w, "raise_"):
                    w.raise_()
                w = w.parentWidget()
            tw.setCurrentItem(it)
            tw.scrollToItem(tw.currentItem())
        except Exception:
            import traceback, logging
            logging.warning("select_seq failed:\n%s", traceback.format_exc())

    def _on_header_clicked(self, col):
        # toggle direction on same col, else select new col. col 0 = source(label).
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = (col != 0)   # text asc default, numbers desc default
        try:
            from PySide6.QtCore import Qt as _Q
            self._tree.header().setSortIndicatorShown(True)
            self._tree.header().setSortIndicator(
                col, _Q.AscendingOrder if self._sort_desc else _Q.DescendingOrder)
        except Exception:
            pass
        self.refresh(_resort_only=True)   # reuse cached data; no 1.2s re-fetch
        try:
            self._save_timer.start()   # persist sort state (debounced)
        except Exception:
            pass

    def _sorted(self, rows, label_fn, tok_fn, restore_fn=None):
        """Order a section's rows per the active sort column. NO Qt sort engine —
        pure Python; the tree just renders the order we return (project: view is a
        dumb projection of sorted data). default_key keeps prior per-section order."""
        c = self._sort_col
        if c is None:
            return rows
        if c == 0:
            key = lambda r: (label_fn(r) or "").lower()
        else:                # 1 tokens, 2 pct (pct monotonic in tokens)
            key = lambda r: int(tok_fn(r) or 0)
        try:
            return sorted(rows, key=key, reverse=self._sort_desc)
        except Exception:
            return rows

    def showEvent(self, e):
        # patch280: run a real refresh on becoming visible if one was skipped
        # while hidden, so the panel is current the moment it's looked at.
        super().showEvent(e)
        if getattr(self, "_pending_refresh", False):
            self._pending_refresh = False
            self.refresh()

    def render_data(self, data):
        """patch301: paint a PRE-COMPUTED inspector payload (from the worker
        thread) without recomputing on the GUI thread. Stashes the payload so
        the existing refresh()/_resort_only path reads it instead of rebuilding
        the manifest. If data is None (worker error), fall back to refresh()."""
        if data is None:
            try:
                self.refresh()
            except Exception:
                pass
            return
        try:
            self._prefetched = data
            self.refresh()
        finally:
            self._prefetched = None

    def refresh(self, _resort_only=False):
        # patch280: a hidden panel (wrong tab/collapsed) skips the ~1250ms
        # fetch; the request is remembered and runs once on showEvent.
        if not self.isVisible():
            self._pending_refresh = True
            return
        if self.ledger.toggle.isChecked() and not _resort_only:
            self.ledger.reload()
        data = self._load_data(_resort_only)
        expanded = self._expanded_titles()
        self._tree.setUpdatesEnabled(False)  # patch307: one repaint, not N
        try:
            self._tree.clear()
            if not data:
                self._total.setText("0 tok")
                self._split.setText("")
                return
            self._refresh_from_manifest(data)
            for _i in range(self._tree.topLevelItemCount()):
                _it = self._tree.topLevelItem(_i)
                _it.setExpanded(_it.text(0) in expanded)
        finally:
            self._tree.setUpdatesEnabled(True)  # also after an empty payload, so the tree never stops painting

    def _load_data(self, resort_only):
        """The payload to paint: the cached one on a re-sort, else the worker's prefetch, else a fetch now."""
        if resort_only and getattr(self, "_data", None) is not None:
            return self._data
        data = getattr(self, "_prefetched", None)  # patch301
        if data is None:
            try:
                data = self._c.context_inspector_data()
            except Exception:
                data = None
        self._data = data
        return data

    def _expanded_titles(self):
        """Titles of the sections open now, else the ones saved in the settings."""
        expanded = set()
        try:
            for _i in range(self._tree.topLevelItemCount()):
                _it = self._tree.topLevelItem(_i)
                if _it.isExpanded():
                    expanded.add(_it.text(0))
        except Exception:
            expanded = set()
        if not expanded:
            try:
                expanded = set(self._c.window.app_config.settings.get("token_inspector_expanded", []) or [])
            except Exception:
                pass
        return expanded

    def _refresh_from_manifest(self, data):
        """Paint the header labels and the five sections from one partition of the manifest."""
        p = partition_manifest(data)
        total = p["total"]
        try:
            self._restore_total.setText(f"· {_fmt(p['restore_full'])} full")
        except Exception:
            pass
        est_total = p["baseline"] + p["chat_tok"] + p["comp_tok"]
        self._total.setText(f"{_fmt(est_total)} tokens")
        _note = (f"  (server {_fmt(total)})" if total and abs(total - est_total) > 50 else "")
        self._split.setText(
            f"instructions {_fmt(p['baseline'])} · context {_fmt(p['chat_tok'])}"
            f" · compactions {_fmt(p['comp_tok'])}{_note}")
        self._fill_instructions(data, p["baseline"], total)
        self._fill_files(p, data.get("files") or [], total)
        self._fill_skills(p, total)
        self._fill_chat(p, total)
        self._fill_compactions(p, total)

    def _fill_instructions(self, data, baseline, total):
        # Instructions — parent shows baseline (authoritative; reconcile holds);
        # children itemize _build_system segments (informational). patch253.
        sec_instr = self._section("Instructions", baseline, total)
        for seg in self._sorted(list(data.get("instructions") or []),
                                label_fn=lambda s: s.get("label") or "",
                                tok_fn=lambda s: s.get("tokens") or 0):
            p = seg.get("path")
            lbl = seg.get("label") or ""
            if p:
                lbl = f"{lbl}  · {Path(p).name}"
            self._row(sec_instr, lbl, int(seg.get("tokens") or 0), total,
                      path=p)  # patch498: dim read as folded

    def _fill_files(self, p, files, total):
        # Files — tokens from the manifest (file_turns, in the reconciling total);
        # state from loaded_files. Active green, folded/evicted grey.
        state, live = p["file_state"], p["live_tok_by_path"]
        active_n = sum(1 for f in files if state.get(f.get("path")) == "active")
        sec_files = self._section("Files", p["file_tok"], total)
        # patch244: header with the active count in green (HTML, col-0 delegate).
        sec_files.setData(0, _HTML_ROLE,
                          f"Files  (<span style='color:{theme.GOOD}'>{active_n}</span>"
                          f" / <span style='color:{_DIM}'>{len(files) - active_n}</span>)"
                          f"  <span style='font-size:11px;'>"
                          f"<span style='color:{theme.GOOD}'>active</span>"
                          f" / <span style='color:{_DIM}'>folded</span></span>")
        _files_default = sorted(files, key=lambda x: (
            state.get(x.get("path")) != "active", x.get("path") or ""))
        for f in self._sorted(_files_default,
                              label_fn=lambda x: Path(x.get("path") or "").name,
                              tok_fn=lambda x: live.get(x.get("path"), 0)):
            path = f.get("path") or ""
            is_active = (state.get(path, "") == "active")
            suffix = "  [finding]" if f.get("has_finding") else ""  # patch497: state shown by dim color
            pos = p.get("file_pos", {}).get(path)
            if pos:
                suffix += f"  \u00b7 {pos['zone']} @{_fmt(pos['offset'])}"
            _r = self._row(sec_files, Path(path).name + suffix, int(live.get(path, 0)), total, path=path,
                           color=(theme.GOOD if is_active else None),
                           dim=(not is_active))
            if pos:
                _r.setToolTip(0, f"starts at token {pos['offset']:,} of the assembled prompt ({pos['zone']}); "
                                 f"removing it makes the server reprocess the {pos['after']:,} tokens after it")
            if is_active:
                for _ci in range(3):
                    _r.setForeground(_ci, QColor(theme.GOOD))

    def _fill_skills(self, p, total):
        # Skills — live skill-span turns grouped by span name (the bloat source;
        # evict-on-end_skill is patch239).
        sec_sk = self._section("Skills", p["skill_tok"], total)
        by_span = {}
        for it in p["skill_turns"]:
            by_span.setdefault(it.get("skill_span_id"), []).append(it)
        _span_groups = [by_span[k] for k in sorted(by_span)]
        _grp_tok = lambda g: sum(int(i.get("tokens") or 0) for i in g)
        _grp_lbl = lambda g: (g[0].get("skill_span") or "(none)")
        for grp in self._sorted(_span_groups, label_fn=_grp_lbl, tok_fn=_grp_tok):
            _sid = grp[0].get("skill_span_id")
            _last = max((int(i.get("seq") or 0) for i in grp), default=0)
            _act = " · ACTIVE" if any(i.get("skill_span_active") for i in grp) else ""
            _lbl = f"{_grp_lbl(grp)}  seq {_sid}→{_last} ({len(grp)} turns){_act}"
            self._row(sec_sk, _lbl, _grp_tok(grp), total, color=theme.WARN)

    def _fill_chat(self, p, total):
        # Chat — remaining conversation turns, then the folded and evicted ones greyed.
        sec_chat = self._section("Chat", p["conv_tok"], total)
        _chat_default = sorted(list(p["conv_turns"]) + list(p["inactive"]), key=lambda x: x.get("seq") or 0)
        for it in self._sorted(_chat_default,
                               label_fn=lambda x: f"{x.get('role','?')} seq {x.get('seq')}",
                               tok_fn=lambda x: x.get("tokens") or 0,
                               restore_fn=lambda x: x.get("full_tokens") or x.get("tokens") or 0):
            _ic = it.get("in_context")
            row_state = ("evicted" if _ic == 2 else "folded" if _ic == 0 else "")
            label = f"{it.get('role','?')} · seq {it.get('seq')}"
            if row_state:
                label += f" ({row_state})"
            self._row(sec_chat, label, it.get("tokens") or 0, total,
                      dim=not it.get("in_assembler"), seq=it.get("seq"),
                      restore=(it.get("full_tokens") or it.get("tokens") or 0))

    def _fill_compactions(self, p, total):
        # Compactions — summaries, level-colored.
        sec_comp = self._section("Compactions", p["comp_tok"], total)
        _comp_default = sorted(p["summaries"], key=lambda x: x.get("seq") or 0)
        for it in self._sorted(_comp_default,
                               label_fn=lambda x: f"L{x.get('level') or 1} seq {x.get('covers_from_seq')}",
                               tok_fn=lambda x: x.get("tokens") or 0):
            lvl = it.get("level") or 1
            cf, ct = it.get("covers_from_seq"), it.get("covers_to_seq")
            label = f"L{lvl} · seq {cf}→{ct} ({it.get('turns_folded',0)} turns)"
            self._row(sec_comp, label, it.get("tokens") or 0, total,
                      color=_LEVEL_COLOR.get(lvl), seq=it.get("covers_from_seq"))


def _tok(items):
    return sum(int(i.get("tokens") or 0) for i in items)


def _is_live_file(i):
    # patch367: a file read counts as Files only while its bytes are live; an evicted stub is Chat
    return i.get("role") == "tool_result" and i.get("path") and i.get("in_context") == 1


def _assembler_key(i):
    # a summary stands where its covered range began; a turn at its own seq
    return int((i.get("covers_from_seq") if i.get("kind") == "summary" else i.get("seq")) or 0)


def position_badge(manifest, baseline, path):
    """r-063: where a file's live bytes sit in the assembled prompt and what removing them costs.

    The prompt is the baseline, then every in_assembler item in assembler order. Removing a file invalidates the
    server's KV cache from its first live read onward, so every token after it is processed again on the next send.
    Returns {'offset', 'tokens', 'after', 'zone'} - zone head, mid or tail by the offset's third of the prompt -
    or None when the file has no live read."""
    live = sorted((i for i in manifest if i.get("in_assembler")), key=_assembler_key)
    total = int(baseline) + _tok(live)
    offset, first = int(baseline), None
    for i in live:
        if _is_live_file(i) and not i.get("skill_span") and i.get("path") == path:
            first = offset if first is None else first
        offset += int(i.get("tokens") or 0)
    if first is None:
        return None
    mine = _tok([i for i in live if _is_live_file(i) and not i.get("skill_span") and i.get("path") == path])
    after = total - first - mine
    zone = "head" if first < total / 3 else ("tail" if first >= 2 * total / 3 else "mid")
    return {"offset": first, "tokens": mine, "after": after, "zone": zone}


def partition_manifest(data):
    """Split an inspector payload into its sections and sums - Qt-free, so the reconcile is testable.

    Partition by MANIFEST FIELDS ONLY (the manifest is delta-0 to the assembler, patch237b), so every bucket is a
    manifest sum and the sections reconcile to the total by construction: Skills are in_assembler turns inside a
    skill_span, Files the non-skill live file reads, Chat everything else."""
    manifest = data.get("manifest") or []
    baseline = int(data.get("baseline") or 0)
    turns = [i for i in manifest if i.get("kind") == "turn" and i.get("in_assembler")]
    summaries = [i for i in manifest if i.get("kind") == "summary" and i.get("in_assembler")]
    skill_turns = [i for i in turns if i.get("skill_span")]
    file_turns = [i for i in turns if not i.get("skill_span") and _is_live_file(i)]
    conv_turns = [i for i in turns if not i.get("skill_span") and not _is_live_file(i)]
    live = {}
    for i in file_turns:
        live[i.get("path")] = live.get(i.get("path"), 0) + int(i.get("tokens") or 0)
    state = {f.get("path"): (f.get("status") or ("evicted" if f.get("evicted") else "active"))
             for f in data.get("files") or []}
    skill_tok, file_tok, conv_tok = _tok(skill_turns), _tok(file_turns), _tok(conv_turns)
    return {
        "baseline": baseline, "total": int(data.get("total") or 0),
        # full-restore footprint: every item's full body + baseline (shows what compaction saved)
        "restore_full": baseline + sum(int(i.get("full_tokens") or i.get("tokens") or 0) for i in manifest),
        "summaries": summaries, "skill_turns": skill_turns, "file_turns": file_turns, "conv_turns": conv_turns,
        "inactive": [i for i in manifest if i.get("kind") == "turn" and not i.get("in_assembler")],
        "skill_tok": skill_tok, "file_tok": file_tok, "conv_tok": conv_tok, "comp_tok": _tok(summaries),
        "chat_tok": skill_tok + file_tok + conv_tok,
        "live_tok_by_path": live, "file_state": state,
        "file_pos": {path: position_badge(manifest, baseline, path) for path in live},
    }
