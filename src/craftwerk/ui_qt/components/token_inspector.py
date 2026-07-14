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

_LEVEL_COLOR = {1: "" + theme.GOOD + "", 2: "" + theme.ACCENT_PURPLE + "", 3: "" + theme.WARN + ""}
_MUTE = "" + theme.FG_MUTE + ""
_DIM = "" + theme.FG_FAINT + ""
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
        doc.setDefaultStyleSheet("body, * { color: " + theme.FG + "; }")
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
        self._total.setStyleSheet("color: " + theme.FG + "; font-size: 13px; font-weight: 600;")
        self._split = QLabel("")
        self._split.setStyleSheet(f"color: {_MUTE}; font-size: 11px;")
        self._restore_total = QLabel("")
        self._restore_total.setStyleSheet(
            "color: " + theme.FG_BRIGHT + "; font-size: 11px; font-weight: 700;")
        link = ("QPushButton { background: transparent; color: " + theme.LINK_ALT + "; "
                "font-size: 11px; border: none; padding: 2px 6px; } "
                "QPushButton:hover { color: " + theme.HIGHLIGHT + "; }")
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
            "QTreeWidget { background: " + theme.BG + "; color: " + theme.FG + "; "
            "border: 1px solid " + theme.HAIRLINE + "; font-size: 12px; }"
            "QHeaderView::section { background: " + theme.BG_HEADER + "; color: " + theme.FG_MUTE + "; "
            "border: none; padding: 4px; font-size: 11px; }"
            "QTreeWidget::item { margin: 1px 0; }")  # patch468: row breathing (456b pattern)
        self._tree.setColumnWidth(0, 300)
        self._tree.setColumnWidth(1, 70)
        self._tree.itemDoubleClicked.connect(self._on_double)
        self._sort_col = None      # None=default per-section order
        self._sort_desc = True
        self._tree.header().setSectionsClickable(True)
        self._tree.header().sectionClicked.connect(self._on_header_clicked)
        self._tree.setItemDelegateForColumn(0, _HtmlCol0Delegate(self._tree))
        lay.addWidget(self._tree, 1)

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
        sec.setForeground(0, QColor(head_color or "" + theme.FG + ""))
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
        if _resort_only and getattr(self, "_data", None) is not None:
            data = self._data
        else:
            _pf = getattr(self, "_prefetched", None)  # patch301
            if _pf is not None:
                data = _pf
            else:
                try:
                    data = self._c.context_inspector_data()
                except Exception:
                    data = None
            self._data = data
        _expanded = set()
        try:
            for _i in range(self._tree.topLevelItemCount()):
                _it = self._tree.topLevelItem(_i)
                if _it.isExpanded():
                    _expanded.add(_it.text(0))
        except Exception:
            _expanded = set()
        if not _expanded:
            try:
                _pe = self._c.window.app_config.settings.get(
                    "token_inspector_expanded", []) or []
                _expanded = set(_pe)
            except Exception:
                pass
        self._tree.setUpdatesEnabled(False)  # patch307: one repaint, not N
        self._tree.clear()
        if not data:
            self._total.setText("0 tok")
            self._split.setText("")
            return

        manifest = data.get("manifest") or []
        baseline = int(data.get("baseline") or 0)
        total = int(data.get("total") or 0)
        files = data.get("files") or []

        turns = [i for i in manifest
                 if i.get("kind") == "turn" and i.get("in_assembler")]
        summaries = [i for i in manifest
                     if i.get("kind") == "summary" and i.get("in_assembler")]
        # B: full-restore footprint = every item's full body + baseline (shows
        # what compaction saved). full_tokens defaults to tokens for active items.
        _restore_full = baseline + sum(
            int(i.get("full_tokens") or i.get("tokens") or 0) for i in manifest)
        try:
            self._restore_total.setText(f"· {_fmt(_restore_full)} full")
        except Exception:
            pass
        # folded/evicted turns (out of context) — shown greyed in Chat w/ restore.
        _inactive = [i for i in manifest
                     if i.get("kind") == "turn" and not i.get("in_assembler")]

        # Partition by MANIFEST FIELDS ONLY (manifest is delta-0 to the assembler,
        # patch237b) so every bucket is a manifest sum and the sections reconcile
        # to total by construction:
        #  - Skills: any in_assembler turn inside a skill_span (incl. the skill
        #    body re-injected by use_skill — that IS skill cost).
        #  - Files:  non-skill file-read tool_results (carry `path`).
        #  - Chat:   everything else (incl. non-file tool output).
        skill_turns = [i for i in turns if i.get("skill_span")]
        file_turns = [i for i in turns
                      if not i.get("skill_span")
                      and i.get("role") == "tool_result" and i.get("path")
                      and i.get("in_context") == 1]  # patch367: live files only
        conv_turns = [i for i in turns
                      if not i.get("skill_span")
                      and not (i.get("role") == "tool_result" and i.get("path")
                               and i.get("in_context") == 1)]  # patch367: evicted file stubs land here
        skill_tok = sum(int(i.get("tokens") or 0) for i in skill_turns)
        file_tok = sum(int(i.get("tokens") or 0) for i in file_turns)
        conv_tok = sum(int(i.get("tokens") or 0) for i in conv_turns)
        comp_tok = sum(int(i.get("tokens") or 0) for i in summaries)
        chat_tok = skill_tok + file_tok + conv_tok

        # live tokens + state per path (tokens from manifest; state loaded_files)
        live_tok_by_path = {}
        for i in file_turns:
            live_tok_by_path[i.get("path")] = \
                live_tok_by_path.get(i.get("path"), 0) + int(i.get("tokens") or 0)
        _state = {}
        for f in files:
            _state[f.get("path")] = (f.get("status")
                                     or ("evicted" if f.get("evicted") else "active"))

        est_total = baseline + chat_tok + comp_tok
        self._total.setText(f"{_fmt(est_total)} tokens")
        _note = (f"  (server {_fmt(total)})" if total and abs(total - est_total) > 50 else "")
        self._split.setText(
            f"instructions {_fmt(baseline)} \u00b7 context {_fmt(chat_tok)}"
            f" \u00b7 compactions {_fmt(comp_tok)}{_note}")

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

        # Files — tokens from the manifest (file_turns, in the reconciling total);
        # state from loaded_files. Active green, folded/evicted grey. Header
        # "(active / total)".
        active_n = sum(1 for f in files if _state.get(f.get("path")) == "active")
        sec_files = self._section("Files", file_tok, total)
        # patch244: header with the active count in green (HTML, col-0 delegate).
        sec_files.setData(0, _HTML_ROLE,
                          f"Files  (<span style='color:{theme.GOOD}'>{active_n}</span>"
                          f" / <span style='color:{_DIM}'>{len(files) - active_n}</span>)"
                          f"  <span style='font-size:11px;'>"
                          f"<span style='color:{theme.GOOD}'>active</span>"
                          f" / <span style='color:{_DIM}'>folded</span></span>")
        _files_default = sorted(files, key=lambda x: (
            _state.get(x.get("path")) != "active", x.get("path") or ""))
        for f in self._sorted(_files_default,
                              label_fn=lambda x: Path(x.get("path") or "").name,
                              tok_fn=lambda x: live_tok_by_path.get(x.get("path"), 0)):
            p = f.get("path") or ""
            st = _state.get(p, "")
            is_active = (st == "active")
            tok = int(live_tok_by_path.get(p, 0))
            flags = []  # patch497: state shown by dim color, no [folded] tag
            if f.get("has_finding"):
                flags.append("finding")
            suffix = (f"  [{', '.join(flags)}]" if flags else "")
            _r = self._row(sec_files, Path(p).name + suffix, tok, total, path=p,
                           color=("" + theme.GOOD + "" if is_active else None),
                           dim=(not is_active))
            if is_active:
                from PySide6.QtGui import QColor as _QC
                for _ci in range(3):
                    _r.setForeground(_ci, _QC("" + theme.GOOD + ""))

        # Skills — live skill-span turns grouped by span name (the bloat source;
        # evict-on-end_skill is patch239).
        sec_sk = self._section("Skills", skill_tok, total)
        by_span = {}
        for it in skill_turns:
            by_span.setdefault(it.get("skill_span_id"), []).append(it)
        _span_groups = [by_span[k] for k in sorted(by_span)]
        _grp_tok = lambda g: sum(int(i.get("tokens") or 0) for i in g)
        _grp_lbl = lambda g: (g[0].get("skill_span") or "(none)")
        for grp in self._sorted(_span_groups, label_fn=_grp_lbl, tok_fn=_grp_tok):
            gtok = _grp_tok(grp)
            _sid = grp[0].get("skill_span_id")
            _name = grp[0].get("skill_span") or "(none)"
            _last = max((int(i.get("seq") or 0) for i in grp), default=0)
            _act = " · ACTIVE" if any(i.get("skill_span_active") for i in grp) else ""
            _lbl = f"{_name}  seq {_sid}→{_last} ({len(grp)} turns){_act}"
            self._row(sec_sk, _lbl, gtok, total,
                      color="" + theme.WARN + "")

        # Chat — remaining conversation turns.
        sec_chat = self._section("Chat", conv_tok, total)
        _chat_rows = list(conv_turns) + list(_inactive)
        _chat_default = sorted(_chat_rows, key=lambda x: x.get("seq") or 0)
        for it in self._sorted(_chat_default,
                              label_fn=lambda x: f"{x.get('role','?')} seq {x.get('seq')}",
                              tok_fn=lambda x: x.get("tokens") or 0,
                              restore_fn=lambda x: x.get("full_tokens") or x.get("tokens") or 0):
            _ic = it.get("in_context")
            _inact = not it.get("in_assembler")
            _state = ("evicted" if _ic == 2 else "folded" if _ic == 0 else "")
            label = f"{it.get('role','?')} \u00b7 seq {it.get('seq')}"
            if _state:
                label += f" ({_state})"
            self._row(sec_chat, label, it.get("tokens") or 0, total,
                      dim=_inact, seq=it.get("seq"),
                      restore=(it.get("full_tokens") or it.get("tokens") or 0))

        # Compactions — summaries, level-colored.
        sec_comp = self._section("Compactions", comp_tok, total)
        _comp_default = sorted(summaries, key=lambda x: x.get("seq") or 0)
        for it in self._sorted(_comp_default,
                              label_fn=lambda x: f"L{x.get('level') or 1} seq {x.get('covers_from_seq')}",
                              tok_fn=lambda x: x.get("tokens") or 0):
            lvl = it.get("level") or 1
            cf, ct = it.get("covers_from_seq"), it.get("covers_to_seq")
            label = f"L{lvl} \u00b7 seq {cf}\u2192{ct} ({it.get('turns_folded',0)} turns)"
            self._row(sec_comp, label, it.get("tokens") or 0, total,
                      color=_LEVEL_COLOR.get(lvl), seq=it.get("covers_from_seq"))

        try:
            for _i in range(self._tree.topLevelItemCount()):
                _it = self._tree.topLevelItem(_i)
                _it.setExpanded(_it.text(0) in _expanded)
        except Exception:
            pass
        try:
            self._tree.setUpdatesEnabled(True)  # patch307: flush the single repaint
        except Exception:
            pass
