"""Workspace editor — main script/file editor (Monaco-backed).

Extracted from components/__init__.py in patch 11.
"""

import base64
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QAction
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCheckBox, QPlainTextEdit, QStackedWidget, QMenu, QSizePolicy,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme
from .monaco import MonacoWebView

class WorkspaceEditor(QWidget):
    def __init__(self, project_path, runner, app_config):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.project_path = project_path
        self.runner = runner
        self.app_config = app_config
        self.current_script = None
        self._pending_js = None
        from PySide6.QtCore import QFileSystemWatcher  # patch380
        self._file_watcher = QFileSystemWatcher(self)
        self._file_watcher.fileChanged.connect(self._on_open_file_changed)
        self._reloading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)

        self.top_bar_widget = QWidget()
        self.top_bar_widget.setStyleSheet("background-color: " + theme.BG_HEADER + "; border-bottom: 1px solid " + theme.HAIRLINE + ";")
        toolbar = QHBoxLayout(self.top_bar_widget)
        toolbar.setContentsMargins(12, 8, 12, 8)
        toolbar.setSpacing(10)

        self.lbl_active = QLabel("<b>unsaved script</b>")
        self.lbl_active.setStyleSheet("color: " + theme.HIGHLIGHT + "; font-size: 13px; border: none;")
        self.lbl_active.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self.btn_open_folder = QPushButton("📂")
        self.btn_open_folder.setToolTip("Show in system file explorer")
        self.btn_open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_folder.setStyleSheet("QPushButton { background: transparent; border: none; font-size: 13px; padding: 0 4px; } QPushButton:hover { color: " + theme.FG_BRIGHT + "; }")
        self.btn_open_folder.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        def _header_menu(pos, widget):
            if not self.current_script: return
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            menu = QMenu(self)
            menu.setStyleSheet("background-color: " + theme.EDITOR_BG + "; color: " + theme.EDITOR_FG + "; border: 1px solid " + theme.HAIRLINE + ";")

            act_exp = QAction("Show in File Explorer", self)
            act_exp.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.current_script.parent))))

            act_copy = QAction("Copy File Path", self)
            act_copy.triggered.connect(lambda: QGuiApplication.clipboard().setText(str(self.current_script)))

            menu.addAction(act_exp)
            menu.addAction(act_copy)
            menu.exec(widget.mapToGlobal(pos))

        self.lbl_active.customContextMenuRequested.connect(lambda pos: _header_menu(pos, self.lbl_active))
        self.btn_open_folder.customContextMenuRequested.connect(lambda pos: _header_menu(pos, self.btn_open_folder))
        self.btn_open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.current_script.parent))) if self.current_script else None)

        toolbar.addWidget(self.lbl_active)
        toolbar.addWidget(self.btn_open_folder)
        toolbar.addStretch()

        self.cb_run_root = QCheckBox("run as project root")
        self.cb_run_root.setChecked(True)
        self.cb_run_root.setToolTip("Copies script to project root before execution.")
        self.cb_run_root.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 11px; border: none;")
        toolbar.addWidget(self.cb_run_root)

        # [monaco-polish-v1] word-wrap + minimap toggles
        self.cb_wrap = QCheckBox("wrap")
        self.cb_wrap.setChecked(self.app_config.settings.get("editor_word_wrap", True))
        self.cb_wrap.setToolTip("Soft-wrap long lines in the editor")
        self.cb_wrap.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 11px; border: none;")
        self.cb_wrap.toggled.connect(self._on_wrap_toggled)
        toolbar.addWidget(self.cb_wrap)

        self.cb_minimap = QCheckBox("minimap")
        self.cb_minimap.setChecked(self.app_config.settings.get("editor_minimap", True))
        self.cb_minimap.setToolTip("Show the code overview minimap on the right")
        self.cb_minimap.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 11px; border: none;")
        self.cb_minimap.toggled.connect(self._on_minimap_toggled_local)
        toolbar.addWidget(self.cb_minimap)

        self.btn_mini_fit = QPushButton("fit")
        self.btn_mini_fit.setCheckable(True)
        self.btn_mini_fit.setChecked(self.app_config.settings.get("editor_minimap_fit", False))
        self.btn_mini_fit.setToolTip("Zoom out minimap to fit the whole file")
        self.btn_mini_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mini_fit.setStyleSheet("QPushButton { color: " + theme.FG_MUTE + "; font-size: 10px; background: transparent; border: none; padding: 2px; } QPushButton:checked { color: " + theme.LINK_ALT + "; font-weight: bold; } QPushButton:hover { color: " + theme.EDITOR_FG + "; }")
        self.btn_mini_fit.toggled.connect(self._on_minimap_fit_toggled)
        toolbar.addWidget(self.btn_mini_fit)


        # WHY: glyphs dropped (emoji baselines, 747-750). Plain buttons: a
        # ResponsiveBar in a stretch-bearing HBox self-measures 0 avail (759/759b);
        # no responsiveness wanted here anyway - the editor panel is wide.
        btn_save = QPushButton("save")
        btn_save.clicked.connect(lambda: self.save(run_after=False))
        btn_run = QPushButton("run")
        btn_run.clicked.connect(lambda: self.save(run_after=True))
        btn_stop = QPushButton("stop")
        btn_stop.clicked.connect(self.runner.stop_script)
        btn_save.setStyleSheet("QPushButton { color: " + theme.LINK + "; font-weight: bold; font-size: 10px; padding: 2px; border-radius: 4px; border: none; background: transparent; } QPushButton:hover { background: " + theme.BG_HOVER + "; color: " + theme.LINK_ALT + "; }")
        btn_run.setStyleSheet("QPushButton { color: " + theme.GOOD + "; font-weight: bold; font-size: 10px; padding: 2px; border-radius: 4px; border: none; background: transparent; } QPushButton:hover { background: " + theme.GOOD_FILL + "; color: white; }")
        btn_stop.setStyleSheet("QPushButton { color: " + theme.BAD + "; font-weight: bold; font-size: 10px; padding: 2px; border-radius: 4px; border: none; background: transparent; } QPushButton:hover { background: " + theme.BAD_FILL + "; color: white; }")
        toolbar.addWidget(btn_save)
        toolbar.addWidget(btn_run)
        toolbar.addWidget(btn_stop)
        layout.addWidget(self.top_bar_widget)

        self.stack = QStackedWidget()
        self.editor_native = QPlainTextEdit()
        self.editor_native.setProperty("no_wheel_delay", True)  # [polish-r3-wheel-marks]
        self.editor_native.setStyleSheet("font-family: 'DejaVu Sans Mono', monospace; font-size: 14px; background-color: " + theme.BG + "; color: " + theme.EDITOR_FG + "; border: 1px solid " + theme.HAIRLINE + ";")
        self.stack.addWidget(self.editor_native)

        self.editor_monaco = MonacoWebView()
        self.editor_monaco.setStyleSheet("border: none; outline: none;")
        self.editor_monaco.page().setBackgroundColor(QColor("" + theme.BG + ""))
        self.editor_monaco.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.editor_monaco.loadFinished.connect(self._on_monaco_loaded)
        self.stack.addWidget(self.editor_monaco)

        layout.addWidget(self.stack)
        self.check_monaco_url()

        if self.app_config.settings.get("use_monaco_editor", False):
            self.stack.setCurrentWidget(self.editor_monaco)

    def check_monaco_url(self):
        if self.editor_monaco.url().isEmpty():
            html_path = Path.home() / ".config" / "craftwerk" / "cache" / "monaco.html"
            if html_path.exists():
                # 1027: content-check - a cached html whose base_url is not under the
                # live cache dir (e.g. old .config/dev_center) is poison; drop it and
                # surface it. Existence-check alone lied for a month (#975 class).
                try:
                    _live = str((Path.home() / ".config" / "craftwerk" / "cache").resolve())
                    if _live not in html_path.read_text(encoding="utf-8", errors="ignore"):
                        html_path.unlink()
                        from craftwerk.ui_qt.shared import global_logs as _gl1027
                        _gl1027.append("System Log",
                            "[EDITOR] stale monaco.html removed (old base_url) - re-download Monaco in Settings.")
                        return
                except Exception:
                    pass  # unreadable -> fall through; the load fails visibly
                self.editor_monaco.setUrl(QUrl.fromLocalFile(str(html_path.resolve())))

    def _on_monaco_loaded(self, ok):
        if ok:
            # Apply configured editor font size now that Monaco's API is ready.
            # apply_global_styles tried this earlier but Monaco wasn't loaded.
            try:
                s_ed = self.app_config.settings.get("editor_font_size", 13)
                m_map = str(self.app_config.settings.get("editor_minimap", True)).lower()
                m_fit = "'fit'" if self.app_config.settings.get("editor_minimap_fit", False) else "'proportional'"
                # [monaco-polish-v1] also apply wrap + scrollBeyondLastLine
                s_wrap = "'on'" if self.app_config.settings.get("editor_word_wrap", True) else "'off'"
                self.editor_monaco.page().runJavaScript(
                    f"if (window.editor) window.editor.updateOptions({{fontSize: {s_ed}, minimap: {{enabled: {m_map}, size: {m_fit}}}, wordWrap: {s_wrap}, scrollBeyondLastLine: true, overviewRulerBorder: false, hideCursorInOverviewRuler: true}});"
                )
            except Exception:
                pass
            if self._pending_js:
                self.editor_monaco.page().runJavaScript(self._pending_js)
                self._pending_js = None

    def animate_edit(self, path, old_text, new_text):
        """patch357: live char-diff morph of old->new in the Monaco buffer.
        Gated by live_diff_view; soft-opens the file if it's not the live
        buffer (queue-fallback, §3). GUI-thread only (caller marshals)."""
        if not self.app_config.settings.get("live_diff_view", True):
            return
        if not self.app_config.settings.get("use_monaco_editor", False):
            return
        try:
            if str(getattr(self, "_current_path", "")) != str(path):
                self.load_script(path)  # soft-open, no focus steal beyond setFocus
            import base64, json
            b64 = base64.b64encode((new_text or "").encode()).decode()
            b64o = base64.b64encode((old_text or "").encode()).decode()
            _sp = int(self.app_config.settings.get("live_diff_speed", 22))
            _hl = bool(self.app_config.settings.get("live_diff_highlight", True))
            # patch386: mirror = expected final -> watcher echo-suppression
            self._last_loaded_text = new_text
            # patch386: cap — whole-file-scale rewrites do NOT typewriter
            try:
                import difflib
                _ops = [o for o in difflib.SequenceMatcher(
                    None, (old_text or "").split(), (new_text or "").split(),
                    autojunk=False).get_opcodes() if o[0] != "equal"]
            except Exception:
                _ops = []
            if len(_ops) > int(self.app_config.settings.get("live_diff_cap", 60)):
                self._cancel_live_typing()
                self.load_script(path)
                return
            js = (
                "(function(){{var d=new TextDecoder();"
                "var o=d.decode(Uint8Array.from(atob('%s'),c=>c.charCodeAt(0)));"
                "var n=d.decode(Uint8Array.from(atob('%s'),c=>c.charCodeAt(0)));"
                "if(window.animateEdit)window.animateEdit(o,n,%d,%s);}})();"
            ) % (b64o, b64, _sp, ("true" if _hl else "false"))
            self.editor_monaco.page().runJavaScript(js)
        except Exception:
            pass

    def _cancel_live_typing(self):  # patch386: snap any in-flight typewriter to final
        try:
            self.editor_monaco.page().runJavaScript(
                "(function(){if(window._dcTypeTimer){clearTimeout(window._dcTypeTimer);"
                "window._dcTypeTimer=null;}if(window._dcTypeFinal!==undefined&&"
                "window._dcTypeFinal!==null&&window.editor&&window.editor.getModel()){"
                "var m=window.editor.getModel();m.applyEdits([{range:m.getFullModelRange(),"
                "text:window._dcTypeFinal}]);}window._dcTypeFinal=null;})();")
        except Exception:
            pass

    def _on_open_file_changed(self, changed_path):  # patch380
        """Disk changed under the open buffer (shell/agent/external edit) -> reload.
        Editors drop a watched path on some platforms after a write; re-add it.
        Guard against the reload itself re-triggering."""
        from PySide6.QtCore import QTimer
        if getattr(self, "_reloading", False):
            return
        cur = getattr(self, "_current_path", "")
        try:
            same = Path(changed_path).resolve() == Path(cur).resolve()
        except Exception:
            same = (str(changed_path) == str(cur))
        if not same:
            return
        def _do():
            self._reloading = True
            try:
                p = Path(cur)
                if p.exists():
                    # patch381: if live-diff on and we have the prior buffer, animate
                    # the external change instead of a blind whole-file reload.
                    old = getattr(self, "_last_loaded_text", None)
                    new = p.read_text(encoding="utf-8", errors="replace")
                    if old is not None and old == new:
                        return  # patch386: echo of our own animated edit
                    want_anim = (self.app_config.settings.get("live_diff_view", True)
                                 and self.app_config.settings.get("use_monaco_editor", False)
                                 and old is not None and old != new
                                 and self.editor_monaco.url().isEmpty() is False)
                    if want_anim:
                        self._last_loaded_text = new  # keep mirror current
                        self.current_script = p; self._current_path = str(p)
                        self.lbl_active.setText(f"<b>{p.name}</b>")
                        self.animate_edit(p, old, new)
                    else:
                        self._cancel_live_typing()  # patch386: never setCode over a live typewriter
                        self.load_script(p)  # re-reads disk + re-pushes to Monaco
            finally:
                # re-arm (a write may have removed the path) + clear guard
                try:
                    if cur not in self._file_watcher.files():
                        self._file_watcher.addPath(str(Path(cur).resolve()))
                except Exception:
                    pass
                self._reloading = False
        # debounce: editors often fire twice per save
        if getattr(self, "_reload_pending", False):
            return  # patch386: coalesce double fileChanged -> ONE _do (the mangle root)
        self._reload_pending = True
        def _wrap():
            self._reload_pending = False
            _do()
        QTimer.singleShot(120, _wrap)

    def load_script(self, path):
        self.current_script = path
        self._current_path = str(path)
        try:  # patch380: re-arm watcher on the freshly opened file
            _old = self._file_watcher.files()
            if _old: self._file_watcher.removePaths(_old)
            self._file_watcher.addPath(str(Path(path).resolve()))
        except Exception:
            pass
        self.lbl_active.setText(f"<b>{path.name}</b>")
        self.lbl_active.setToolTip(str(path.resolve()))
        text = path.read_text(encoding="utf-8", errors="replace")
        self._last_loaded_text = text  # patch381: mirror for external-diff

        if self.app_config.settings.get("use_monaco_editor", False):
            b64_text = base64.b64encode(text.encode("utf-8")).decode("ascii")
            js = f"""
            (function() {{
                var attempts = 0;
                function trySet() {{
                    if (typeof window.setCode === 'function') {{
                        try {{
                            var bin = window.atob("{b64_text}");
                            var bytes = new Uint8Array(bin.length);
                            for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
                            window.setCode(new TextDecoder().decode(bytes));
                        }} catch(e) {{ console.error("Base64 decode failed: " + e); }}
                    }} else if (attempts < 50) {{
                        attempts++;
                        setTimeout(trySet, 100);
                    }} else {{
                        console.error("Monaco window.setCode never became available.");
                    }}
                }}
                trySet();
            }})();
            """
            if self.editor_monaco.url().isEmpty():
                self._pending_js = js
                self.check_monaco_url()
            else:
                self.editor_monaco.page().runJavaScript(js)
            self.editor_monaco.setFocus()
        else:
            self.editor_native.setPlainText(text)
            self.editor_native.setFocus()

    # [monaco-polish-v1]
    def _on_wrap_toggled(self, v):
        self.app_config.settings["editor_word_wrap"] = bool(v)
        self.app_config.save()
        mode = "'on'" if v else "'off'"
        try:
            self.editor_monaco.page().runJavaScript(
                f"if (window.editor) {{ window.editor.updateOptions({{wordWrap: {mode}}}); window.editor.layout(); }}"
            )
        except Exception:
            pass
        # Native QPlainTextEdit equivalent
        try:
            from PySide6.QtWidgets import QPlainTextEdit as _PTE
            self.editor_native.setLineWrapMode(
                _PTE.LineWrapMode.WidgetWidth if v else _PTE.LineWrapMode.NoWrap
            )
        except Exception:
            pass

    def _on_minimap_toggled_local(self, v):
        self.app_config.settings["editor_minimap"] = bool(v)
        self.app_config.save()
        self._update_minimap_opts()

    def _on_minimap_fit_toggled(self, v):
        self.app_config.settings["editor_minimap_fit"] = bool(v)
        self.app_config.save()
        self._update_minimap_opts()

    def _update_minimap_opts(self):
        m_map = "true" if self.cb_minimap.isChecked() else "false"
        m_fit = "'fit'" if getattr(self, "btn_mini_fit", None) and self.btn_mini_fit.isChecked() else "'proportional'"
        try:
            self.editor_monaco.page().runJavaScript(
                f"if (window.editor) {{ window.editor.updateOptions({{minimap: {{enabled: {m_map}, size: {m_fit}}}}}); window.editor.layout(); }}"
            )
        except Exception:
            pass


    def save(self, run_after=False):
        """Save dispatcher.

        - Save button (run_after=False) on an unsaved buffer → prompts
          for a permanent location, then writes.
        - Run button (run_after=True) on an unsaved buffer → dumps to
          a hidden scratch file under .craftwerk/scripts/ and runs it
          without prompting. The user's copy-paste-evaluate loop is
          uninterrupted.
        - Either button on a saved buffer → writes in place and (if
          run_after) executes.
        """
        is_unsaved = self.current_script is None

        if is_unsaved and not run_after:
            # Plain Save on an unsaved buffer → ask where
            from PySide6.QtWidgets import QFileDialog
            default_dir = self.project_path / ".craftwerk" / "scripts"
            default_dir.mkdir(parents=True, exist_ok=True)
            path_str, _ = QFileDialog.getSaveFileName(
                self, "Save Script As",
                str(default_dir / "scratch.py"),
                "Python Files (*.py);;All Files (*)"
            )
            if not path_str:
                return
            self.current_script = Path(path_str)
            self.lbl_active.setText(f"<b>{self.current_script.name}</b>")
            self.lbl_active.setToolTip(str(self.current_script.resolve()))

        # Decide the target path. For unsaved+run, use a hidden scratch file
        # the user never has to think about.
        if is_unsaved and run_after:
            scratch_dir = self.project_path / ".craftwerk" / "scripts"
            scratch_dir.mkdir(parents=True, exist_ok=True)
            target = scratch_dir / ".scratch_autorun.py"
        else:
            target = self.current_script

        def _on_save(text):
            target.write_text(str(text), encoding="utf-8")

            if is_unsaved and run_after:
                global_logs.append(
                    "System Log",
                    f"[INFO] Running unsaved buffer via {target.name}"
                )
            else:
                global_logs.append("System Log", f"[INFO] Saved {target.name}")

            if not run_after:
                return

            # If "Run as Project Root" is checked, copy to root, run, clean up.
            # Same path for scratch and saved scripts — the runner already
            # handles the cleanup flag.
            if getattr(self, 'cb_run_root', None) and self.cb_run_root.isChecked():
                import shutil
                tmp_path = self.project_path / f".tmp_{target.name}"
                shutil.copy2(target, tmp_path)
                self.runner.run_script(tmp_path, self.project_path, cleanup=True)
            else:
                self.runner.run_script(target, self.project_path)

        if self.app_config.settings.get("use_monaco_editor", False):
            self.editor_monaco.page().runJavaScript(
                "window.getCode ? window.getCode() : ''", _on_save
            )
        else:
            _on_save(self.editor_native.toPlainText())
