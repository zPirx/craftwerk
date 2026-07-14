"""Diff viewer panel — side-by-side review of proposed file edits.

Extracted from components/__init__.py in patch 11. Renders via Monaco
diff editor in a QWebEngineView.
"""

import base64
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QCheckBox,
    QLabel, QListWidget, QSplitter, QInputDialog,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme
from .monaco import MonacoWebView, DIFF_EDITOR_TEMPLATE

class DiffPanel(QWidget):
    def __init__(self, app_config):
        super().__init__()
        self.app_config = app_config
        self.queue = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # top toolbar with wrap + minimap toggles for the diff
        top_bar = QWidget()
        top_bar.setStyleSheet("background-color: " + theme.BG_HEADER + "; border-bottom: 1px solid " + theme.HAIRLINE + ";")
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(12, 6, 12, 6)
        tb_lay.setSpacing(10)

        lbl_hdr = QLabel("<b>Diff Viewer</b>")
        lbl_hdr.setStyleSheet("color: " + theme.HIGHLIGHT + "; font-size: 12px; border: none;")
        tb_lay.addWidget(lbl_hdr)
        tb_lay.addStretch()

        self.cb_diff_wrap = QCheckBox("wrap")
        self.cb_diff_wrap.setChecked(self.app_config.settings.get("diff_word_wrap", False))
        self.cb_diff_wrap.setToolTip("Soft-wrap long lines in the diff viewer")
        self.cb_diff_wrap.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 11px; border: none;")
        self.cb_diff_wrap.toggled.connect(self._on_diff_wrap_toggled)
        tb_lay.addWidget(self.cb_diff_wrap)

        self.cb_diff_minimap = QCheckBox("text minimap")
        self.cb_diff_minimap.setChecked(self.app_config.settings.get("diff_minimap", True))
        self.cb_diff_minimap.setToolTip("Show the code miniature map on the right")
        self.cb_diff_minimap.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 11px; border: none;")
        self.cb_diff_minimap.toggled.connect(self._on_diff_minimap_toggled)
        tb_lay.addWidget(self.cb_diff_minimap)

        self.btn_diff_mini_fit = QPushButton("fit")
        self.btn_diff_mini_fit.setCheckable(True)
        self.btn_diff_mini_fit.setChecked(self.app_config.settings.get("diff_minimap_fit", False))
        self.btn_diff_mini_fit.setToolTip("Zoom out minimap to fit the whole file")
        self.btn_diff_mini_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_diff_mini_fit.setStyleSheet("QPushButton { color: " + theme.FG_MUTE + "; font-size: 10px; background: transparent; border: none; padding: 2px; } QPushButton:checked { color: " + theme.LINK_ALT + "; font-weight: bold; } QPushButton:hover { color: " + theme.EDITOR_FG + "; }")
        self.btn_diff_mini_fit.toggled.connect(self._on_diff_minimap_fit_toggled)
        tb_lay.addWidget(self.btn_diff_mini_fit)

        self.cb_diff_overview = QCheckBox("diff map")
        self.cb_diff_overview.setChecked(self.app_config.settings.get("diff_overview", True))
        self.cb_diff_overview.setToolTip("Show the diff overview ruler (the red/green map on the far right)")
        self.cb_diff_overview.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 11px; border: none;")
        self.cb_diff_overview.toggled.connect(self._on_diff_overview_toggled)
        tb_lay.addWidget(self.cb_diff_overview)
        layout.addWidget(top_bar)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(self.splitter, 1)

        # Left pane: queue
        left_pane = QWidget()
        left_pane.setStyleSheet("background: " + theme.BG_DEEP + ";")
        left_lay = QVBoxLayout(left_pane)
        left_lay.setContentsMargins(5, 5, 5, 5)

        hdr = QLabel("Pending Approvals")
        hdr.setStyleSheet("color: " + theme.FG_FAINT + "; font-weight: bold; font-size: 11px;")
        left_lay.addWidget(hdr)

        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("background: " + theme.EDITOR_BG + "; border: 1px solid " + theme.HAIRLINE + "; font-size: 11px;")
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        left_lay.addWidget(self.list_widget)

        # Right pane: Monaco + buttons
        right_pane = QWidget()
        right_lay = QVBoxLayout(right_pane)
        right_lay.setContentsMargins(0, 0, 0, 0)

        self.editor = MonacoWebView()
        self.editor.page().setBackgroundColor(QColor("" + theme.BG + ""))
        self.editor.setProperty("no_wheel_delay", True)
        right_lay.addWidget(self.editor, 1)

        btn_lay = QHBoxLayout()
        btn_lay.setContentsMargins(8, 8, 8, 8)

        self.btn_discard = QPushButton("✗ Discard")
        self.btn_discard.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_discard.setStyleSheet("QPushButton { background: " + theme.BAD_FILL + "; color: white; padding: 6px 12px; border-radius: 4px; font-weight: bold; } QPushButton:hover { background: " + theme.BAD + "; }")
        self.btn_discard.clicked.connect(self._discard_current)

        self.btn_apply = QPushButton("✓ Apply")
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.setStyleSheet("QPushButton { background: " + theme.GOOD_FILL + "; color: white; padding: 6px 12px; border-radius: 4px; font-weight: bold; } QPushButton:hover { background: " + theme.GOOD + "; }")
        self.btn_apply.clicked.connect(self._apply_current)

        btn_lay.addStretch()
        btn_lay.addWidget(self.btn_discard)
        btn_lay.addWidget(self.btn_apply)
        right_lay.addLayout(btn_lay)

        self.splitter.addWidget(left_pane)
        self.splitter.addWidget(right_pane)
        self.splitter.setSizes([250, 800])

        self._init_html()
        self.editor.loadFinished.connect(self._on_monaco_loaded)

    def _debug(self, msg):
        from agentkern import debug as _dbg
        _dbg.log("monaco", str(msg))

    def _on_diff_wrap_toggled(self, v):
        self.app_config.settings["diff_word_wrap"] = bool(v)
        self.app_config.save()
        mode = "'on'" if v else "'off'"

        # Get the user's actual minimap preference
        mini = "true" if self.app_config.settings.get("diff_minimap", True) else "false"
        m_fit = "'fit'" if self.app_config.settings.get("diff_minimap_fit", False) else "'proportional'"

        js = f"""
        if (window.editor) {{
            // Tell Monaco to wrap text
            window.editor.updateOptions({{wordWrap: {mode}}});

            // Monaco implicitly disables the minimap in diffs when wordWrap changes.
            // Re-assert the user's preference immediately:
            var orig = window.editor.getOriginalEditor();
            var mod = window.editor.getModifiedEditor();
            if (orig) orig.updateOptions({{minimap: {{enabled: {mini}, size: {m_fit}}}}});
            if (mod) mod.updateOptions({{minimap: {{enabled: {mini}, size: {m_fit}}}}});
        }}
        """
        try:
            self.editor.page().runJavaScript(js)
            self._debug("diff wrap -> " + mode)
        except Exception as e:
            self._debug("diff wrap failed: " + str(e))

    def _on_diff_minimap_toggled(self, v):
        self.app_config.settings["diff_minimap"] = bool(v)
        self.app_config.save()
        self._update_diff_minimap_opts()

    def _on_diff_minimap_fit_toggled(self, v):
        self.app_config.settings["diff_minimap_fit"] = bool(v)
        self.app_config.save()
        self._update_diff_minimap_opts()

    def _update_diff_minimap_opts(self):
        m_map = "true" if self.cb_diff_minimap.isChecked() else "false"
        m_fit = "'fit'" if getattr(self, "btn_diff_mini_fit", None) and self.btn_diff_mini_fit.isChecked() else "'proportional'"
        try:
            self.editor.page().runJavaScript(
                f"if (window.editor) {{ "
                f"  var orig = window.editor.getOriginalEditor(); "
                f"  var mod = window.editor.getModifiedEditor(); "
                f"  if (orig) orig.updateOptions({{minimap: {{enabled: {m_map}, size: {m_fit}}}}}); "
                f"  if (mod) mod.updateOptions({{minimap: {{enabled: {m_map}, size: {m_fit}}}}}); "
                f"}}"
            )
            self._debug(f"diff text minimap -> {m_map}, size -> {m_fit}")
        except Exception as e:
            self._debug("diff text minimap failed: " + str(e))

    def _on_diff_overview_toggled(self, v):
        self.app_config.settings["diff_overview"] = bool(v)
        self.app_config.save()
        mode = "true" if v else "false"
        try:
            self.editor.page().runJavaScript(
                f"if (window.editor) {{ "
                f"  window.editor.updateOptions({{renderOverviewRuler: {mode}}}); "
                f"  if ({mode}) document.body.classList.add('show-diff-map'); "
                f"  else document.body.classList.remove('show-diff-map'); "
                f"}}"
            )
            self._debug("diff overview map -> " + mode)
        except Exception as e:
            self._debug("diff overview map failed: " + str(e))

    def _on_monaco_loaded(self, ok):
        self._debug("Monaco diff editor loadFinished ok=" + str(ok))
        if ok:
            s_ed = self.app_config.settings.get('editor_font_size', 13)
            wrap = "'on'" if self.app_config.settings.get("diff_word_wrap", False) else "'off'"
            mini = "true" if self.app_config.settings.get("diff_minimap", True) else "false"
            over = "true" if self.app_config.settings.get("diff_overview", True) else "false"
            m_fit = "'fit'" if self.app_config.settings.get("diff_minimap_fit", False) else "'proportional'"
            self.editor.page().runJavaScript(
                f"if (window.editor) {{ "
                f"  window.editor.updateOptions({{renderOverviewRuler: {over}}}); "
                f"  if ({over}) document.body.classList.add('show-diff-map'); "
                f"  else document.body.classList.remove('show-diff-map'); "
                f"  var orig = window.editor.getOriginalEditor(); "
                f"  var mod = window.editor.getModifiedEditor(); "
                f"  if (orig) orig.updateOptions({{fontSize: {s_ed}, wordWrap: {wrap}, minimap: {{enabled: {mini}, size: {m_fit}}}}}); "
                f"  if (mod) mod.updateOptions({{fontSize: {s_ed}, wordWrap: {wrap}, minimap: {{enabled: {mini}, size: {m_fit}}}}}); "
                f"}}"
            )

    def _init_html(self):
        cache_dir = Path.home() / ".config" / "craftwerk" / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        html_path = cache_dir / "diff.html"
        monaco_dir = cache_dir / "monaco"
        base_url = (monaco_dir / "package" / "min").resolve().as_uri()

        wrap_initial = "'on'" if self.app_config.settings.get("diff_word_wrap", False) else "'off'"
        minimap_initial = str(self.app_config.settings.get("diff_minimap", True)).lower()
        overview_initial = str(self.app_config.settings.get("diff_overview", True)).lower()
        font_size = self.app_config.settings.get("editor_font_size", 13)
        body_classes = "show-diff-map" if overview_initial == "true" else ""

        html = DIFF_EDITOR_TEMPLATE.format(
            base_url=base_url,
            wrap_initial=wrap_initial,
            minimap_initial=minimap_initial,
            overview_initial=overview_initial,
            font_size=font_size,
            body_classes=body_classes,
        )
        html_path.write_text(html, encoding="utf-8")
        self._debug("wrote diff.html: wrap=" + wrap_initial +
                    " text_minimap=" + minimap_initial +
                    " diff_map=" + overview_initial)

        self.editor.setUrl(QUrl.fromLocalFile(str(html_path.resolve())))

    def enqueue_diff(self, path, orig, prop, tool_name, callback):
        item = {"path": str(path), "orig": str(orig), "prop": str(prop), "tool": str(tool_name), "cb": callback}
        self.queue.append(item)
        from pathlib import Path
        self.list_widget.addItem(f"[{tool_name}] {Path(str(path)).name}")
        if self.list_widget.count() == 1:
            self.list_widget.setCurrentRow(0)

    def _on_row_changed(self, row):
        if row < 0 or row >= len(self.queue):
            self.editor.page().runJavaScript("if(window.setDiff) window.setDiff('', '', 'plaintext');")
            return
        item = self.queue[row]
        o_b64 = base64.b64encode(item["orig"].encode("utf-8")).decode("ascii")
        p_b64 = base64.b64encode(item["prop"].encode("utf-8")).decode("ascii")
        ext = Path(item["path"]).suffix.lower().replace(".", "")
        lang = "python" if ext == "py" else ("javascript" if ext in ("js", "jsx") else ("typescript" if ext in ("ts", "tsx") else "plaintext"))

        js = f"""
            (function() {{
                function trySet() {{
                    if (typeof window.setDiff === 'function') {{
                        var o = new TextDecoder().decode(Uint8Array.from(atob("{o_b64}"), c => c.charCodeAt(0)));
                        var p = new TextDecoder().decode(Uint8Array.from(atob("{p_b64}"), c => c.charCodeAt(0)));
                        window.setDiff(o, p, "{lang}");
                    }} else setTimeout(trySet, 100);
                }}
                trySet();
            }})();
        """
        self.editor.page().runJavaScript(js)

    def _apply_current(self):
        row = self.list_widget.currentRow()
        if row < 0: return
        item = self.queue.pop(row)
        self.list_widget.takeItem(row)
        item["cb"](True)

    def _discard_current(self):
        row = self.list_widget.currentRow()
        if row < 0: return
        reason, ok = QInputDialog.getText(self, "Discard", "Reason for discarding:")
        if ok:
            item = self.queue.pop(row)
            self.list_widget.takeItem(row)
            item["cb"](False, reason)
