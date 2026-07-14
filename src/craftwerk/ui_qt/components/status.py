"""Status row — service-health LEDs + services dropdown.

Extracted from components/__init__.py in patch 11.
"""

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    Qt, QTimer, QProcess, Signal,
)
from PySide6.QtGui import QPainter, QBrush, QColor
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QMenu, QToolButton, QSizePolicy,
)

from craftwerk.ui_qt.shared import global_logs
from craftwerk.ui_qt.shared import theme

class _StatusLedDot(QWidget):
    """A small painted circle for status indicators."""
    def __init__(self, size=7, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._state = "idle"

    def set_state(self, state):
        self._state = state
        self.update()

    def paintEvent(self, event):
        from PySide6.QtCore import Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._state == "up":
            color = QColor("" + theme.GOOD + "")
        elif self._state == "down":
            color = QColor("" + theme.BAD + "")
        elif self._state == "checking":
            color = QColor("" + theme.WARN + "")
        else:
            color = QColor("" + theme.FG_FAINT + "")

        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, self.width(), self.height())


class StatusLedRow(QWidget):
    # Probe results emitted from background threads. Signals
    # marshal automatically to the receiver's (main) thread,
    # unlike QTimer.singleShot which silently fails when called
    # from a Python thread without a Qt event loop.
    _probe_result = Signal(str, bool, str, str, str)

    """A horizontal row of small colored LEDs for service status. Each LED
    polls its endpoint on a timer. Green = reachable, red = unreachable,
    amber = checking. Click toggles a manual re-check.

    Renders cleanly inside QTabWidget.setCornerWidget()."""
    def __init__(self, parent=None, app_config=None, project_root=None):
        super().__init__(parent)
        self.app_config = app_config
        self.project_root = project_root
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self.setMinimumHeight(22)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setSpacing(12)

        # Services list: always start with the LLM (resolved dynamically
        # from settings), then append everything from services.json.
        self._services = [("llm", "LLM", self._resolve_llm_url)]
        for svc in self._load_services_json():
            name = svc.get("name", "service")
            url  = svc.get("health_url", "")
            if url:
                self._services.append((name, name, url))

        self._logged_first_failure = set()
        self._labels = {}
        self._states = {}

        # Probe results from background threads marshal to the main thread
        # via this Signal. QTimer.singleShot from a worker thread silently
        # fails when the worker has no Qt event loop — this was the LED
        # bug for hotfixes 13–18.
        self._probe_result.connect(self._apply_result)

        for key, label, url in self._services:
            display_url = url() if callable(url) else url
            wrap = QWidget()
            wrap.setCursor(Qt.CursorShape.PointingHandCursor)
            wrap.setMinimumWidth(58)
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(2, 0, 2, 0)
            wl.setSpacing(5)

            led = _StatusLedDot(size=7, parent=wrap)
            led.set_state("idle")
            led.setToolTip(f"{label}: checking… ({display_url})")

            txt = QLabel(label)
            txt.setStyleSheet("color: " + theme.FG_MUTE + "; font-size: 10px;")
            txt.setCursor(Qt.CursorShape.PointingHandCursor)

            wl.addWidget(led)
            wl.addWidget(txt)
            lay.addWidget(wrap)

            self._labels[key] = (led, txt, url)
            self._states[key] = "checking"

            wrap._led_key = key
            for child in (wrap, led, txt):
                child.installEventFilter(self)

        self._timer = QTimer(self)
        def _probed_check_all():
            import time as _pt
            _s = _pt.time()
            try:
                self._check_all()
            finally:
                _d = (_pt.time() - _s) * 1000
                if _d > 60:
                    print(f"[FREEZE-PROBE] status._check_all: {_d:.0f}ms", flush=True)
        self._timer.timeout.connect(_probed_check_all)
        self._timer.start(5000)
        QTimer.singleShot(500, self._check_all)

    def _check_all(self):
        for key, _, _ in self._services:
            self._check_one(key)

    def _check_one(self, key):
        if key not in self._labels:
            return
        led, txt, url = self._labels[key]
        led.set_state("checking")
        # Run the actual HTTP check off the UI thread.
        import threading
        threading.Thread(target=self._do_check, args=(key, url), daemon=True).start()

    def _do_check(self, key, url):
        """Background HTTP probe. Logs first failure per service so silent
        misconfigurations surface in the System Log. Result is delivered
        via the _probe_result signal — which marshals safely from this
        worker thread to the main thread where _apply_result lives.

        DO NOT use QTimer.singleShot here — this thread has no Qt event
        loop, so the timer would never fire and the LEDs would stay grey
        forever. (That was the LED bug for 7 hotfixes running.)"""
        import urllib.request
        import urllib.error
        if callable(url):
            try:
                url = url()
            except Exception as e:
                global_logs.append("System Log",
                    f"[STATUS] {key} url resolver failed: {e}")
                url = ""
        ok = False
        err = ""
        code = None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "craftwerk-led"})
            with urllib.request.urlopen(req, timeout=1.5) as r:
                code = r.status
                ok = 200 <= code < 500
        except urllib.error.HTTPError as e:
            code = e.code
            ok = 400 <= e.code < 500
            err = f"HTTP {e.code}"
        except urllib.error.URLError as e:
            err = f"{e.reason}".strip() or "connection failed"
        except Exception as e:
            err = str(e)[:80] or type(e).__name__

        if not ok and key not in self._logged_first_failure:
            self._logged_first_failure.add(key)
            global_logs.append("System Log",
                f"[STATUS] {key} probe failed at {url} — {err or f'HTTP {code}'}")
        elif ok and key in self._logged_first_failure:
            self._logged_first_failure.discard(key)
            global_logs.append("System Log",
                f"[STATUS] {key} is now reachable at {url}")
            try:
                cfg = self.app_config
                _mn = cfg.settings.get("llm_model", "") if cfg else ""
                from pathlib import Path as _P
                import yaml as _yl
                _md = _P.home() / ".config" / "craftwerk" / "models"
                _mc = {}
                if _mn and _md.exists():
                    for _f in _md.glob("*.yaml"):
                        try: _d = _yl.safe_load(_f.read_text()) or {}
                        except Exception: continue
                        if _d.get("model_name") != _mn: continue
                        _sp = _d.get("server_parameters", {}) or {}
                        _mc = {"host": str((_sp.get("host", {}) or {}).get("default", "127.0.0.1")),
                               "port": str((_sp.get("port", {}) or {}).get("default", "8080")),
                               "context_hard_limit": (_sp.get("n_ctx", {}) or {}).get("default")}
                        break
                if _mc:
                    from agentkern.compaction import log_window_check
                    log_window_check(_mc, lambda m: global_logs.append("System Log", m))
            except Exception:
                pass

        ts = datetime.now().strftime("%H:%M:%S")
        # Emit a signal — thread-safe, marshals to main thread automatically.
        self._probe_result.emit(key, ok, ts, err, url)

    def _apply_result(self, key, ok, ts, err, actual_url=None):
        if key not in self._labels:
            return
        led, txt, url_or_cb = self._labels[key]
        display = actual_url or (url_or_cb() if callable(url_or_cb) else url_or_cb)
        if ok:
            led.set_state("up")
            led.setToolTip(f"{key}: online — {display}\nlast check {ts}")
        else:
            led.set_state("down")
            tip = f"{key}: offline — {display}\nlast check {ts}"
            if err:
                tip += f"\n({err})"
            led.setToolTip(tip)

    def eventFilter(self, obj, event):
        """Catch mouse-press on any child of a wrap row and trigger a recheck."""
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.MouseButtonPress:
            # Walk up to find the wrap widget (which carries _led_key)
            w = obj
            while w is not None:
                if hasattr(w, "_led_key"):
                    self._check_one(w._led_key)
                    return True
                w = w.parentWidget() if hasattr(w, "parentWidget") else None
        return super().eventFilter(obj, event)

    def _resolve_llm_url(self):
        """Resolve the active model's host/port from the global model YAMLs.
        Uses the app_config passed at construction time. Probes /v1/models
        which every OpenAI-compatible server exposes.

        Note: YAMLs often set host='0.0.0.0' so the server listens on every
        interface. That's correct for binding but wrong for connecting —
        normalize to 127.0.0.1 for the probe URL only."""
        import yaml
        host, port = "127.0.0.1", "8080"
        try:
            cfg = self.app_config
            if cfg is None:
                global_logs.append("System Log",
                    "[STATUS] LLM resolver: no app_config — falling back to localhost:8080")
                return "http://127.0.0.1:8080/v1/models"
            model_name = cfg.settings.get("llm_model", "")
            from pathlib import Path as _P
            models_dir = _P.home() / ".config" / "craftwerk" / "models"
            if not model_name:
                global_logs.append("System Log",
                    "[STATUS] LLM resolver: no llm_model selected in settings")
            elif not models_dir.exists():
                global_logs.append("System Log",
                    f"[STATUS] LLM resolver: models dir missing at {models_dir}")
            else:
                found = False
                for f in models_dir.glob("*.yaml"):
                    try:
                        data = yaml.safe_load(f.read_text()) or {}
                    except Exception:
                        continue
                    if data.get("model_name") != model_name:
                        continue
                    sp = data.get("server_parameters", {}) or {}
                    host = (sp.get("host", {}) or {}).get("default", "127.0.0.1")
                    port = (sp.get("port", {}) or {}).get("default", "8080")
                    found = True
                    break
                if not found:
                    global_logs.append("System Log",
                        f"[STATUS] LLM resolver: no YAML matches model_name='{model_name}'")
            # Normalize wildcard bind addresses to loopback for probing.
            if host in ("0.0.0.0", "::", ""):
                host = "127.0.0.1"
            return f"http://{host}:{port}/v1/models"
        except Exception as e:
            global_logs.append("System Log", f"[STATUS] LLM resolver crashed: {e}")
            return "http://127.0.0.1:8080/v1/models"

    def _load_services_json(self):
        """Read .craftwerk/services.json. Returns a list of service dicts,
        OR the legacy hardcoded backend/frontend pair when no services.json
        exists. Keeps existing projects working without forcing them to
        add a config file."""
        from pathlib import Path as _P

        if not self.project_root:
            return []
        svc_file = _P(self.project_root) / ".craftwerk" / "services.json"
        if not svc_file.exists():
            return []
        try:
            data = json.loads(svc_file.read_text(encoding="utf-8"))
            services = data.get("services", []) or []
            return [s for s in services if isinstance(s, dict) and s.get("name")]
        except Exception as e:
            global_logs.append("System Log",
                f"[STATUS] failed to parse services.json: {e}")
            return []


class ServicesButton(QToolButton):
    """A compact dropdown menu listing services from .craftwerk/services.json.
    Each service gets start / stop / restart actions. Owns a QProcess per
    started service so the user can stop it from the same menu.

    Placed next to the StatusLedRow in the tab corner — its label updates
    to show running count, e.g. 'services (2) ▾'."""

    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self.project_root = Path(project_root) if project_root else None
        self._procs = {}  # name -> QProcess
        self.setText("services ▾")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "QToolButton { background: transparent; color: " + theme.FG_MUTE + "; "
            "font-size: 10px; border: none; padding: 2px 6px; } "
            "QToolButton:hover { color: " + theme.LINK_ALT + "; } "
            "QToolButton::menu-indicator { image: none; width: 0; }"
        )
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menu = QMenu(self)
        self._menu.setStyleSheet(
            "QMenu { background: " + theme.EDITOR_BG + "; color: " + theme.EDITOR_FG + "; border: 1px solid " + theme.HAIRLINE + "; }"
            "QMenu::item { padding: 4px 18px; }"
            "QMenu::item:selected { background: " + theme.HAIRLINE + "; }"
        )
        self.setMenu(self._menu)
        self._menu.aboutToShow.connect(self._rebuild_menu)
        self._rebuild_menu()

    def _load_services(self):
        """Same fallback logic as StatusLedRow._load_services_json — keep
        the two in sync so what shows up as LEDs is what's startable here."""
        if not self.project_root:
            return []
        svc_file = self.project_root / ".craftwerk" / "services.json"
        if not svc_file.exists():
            return []
        try:
            data = json.loads(svc_file.read_text(encoding="utf-8"))
            services = data.get("services", []) or []
            return [s for s in services if isinstance(s, dict) and s.get("name")]
        except Exception:
            return []

    def _rebuild_menu(self):
        self._menu.clear()
        services = self._load_services()
        if not services:
            act = self._menu.addAction("(no services configured)")
            act.setEnabled(False)
            return

        running = 0
        for svc in services:
            name = svc["name"]
            proc = self._procs.get(name)
            is_running = bool(proc and proc.state() == QProcess.ProcessState.Running)
            if is_running:
                running += 1
            header = self._menu.addAction(
                f"{'●' if is_running else '○'}  {name}")
            header.setEnabled(False)
            f = header.font(); f.setBold(True); header.setFont(f)

            if not svc.get("command"):
                disabled = self._menu.addAction("    (no command set)")
                disabled.setEnabled(False)
            else:
                act_start = self._menu.addAction("    ▶ start")
                act_start.setEnabled(not is_running)
                act_start.triggered.connect(
                    lambda _=False, s=svc: self._start_service(s))
                act_stop = self._menu.addAction("    ⏹ stop")
                act_stop.setEnabled(is_running)
                act_stop.triggered.connect(
                    lambda _=False, n=name: self._stop_service(n))
                act_restart = self._menu.addAction("    ↻ restart")
                act_restart.triggered.connect(
                    lambda _=False, s=svc: self._restart_service(s))
            self._menu.addSeparator()

        # Update label to show running count
        label = "services ▾" if running == 0 else f"services ({running}) ▾"
        self.setText(label)

    def _expand_path(self, value: str) -> str:
        if not isinstance(value, str) or not self.project_root:
            return value
        return value.replace("{project_root}", str(self.project_root))

    def _start_service(self, svc):
        name = svc["name"]
        if name in self._procs and self._procs[name].state() == QProcess.ProcessState.Running:
            global_logs.append("System Log", f"[SERVICE] {name} already running")
            return
        cmd = self._expand_path(svc.get("command", ""))
        cwd = self._expand_path(svc.get("cwd", "")) or (
            str(self.project_root) if self.project_root else None)
        env = svc.get("env", {}) or {}

        proc = QProcess(self)
        if cwd:
            proc.setWorkingDirectory(cwd)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        # Apply env additively (preserve current env, override the listed keys)
        proc_env = proc.processEnvironment()
        if proc_env.isEmpty():
            from PySide6.QtCore import QProcessEnvironment
            proc_env = QProcessEnvironment.systemEnvironment()
        for k, v in env.items():
            proc_env.insert(str(k), str(v))
        proc.setProcessEnvironment(proc_env)

        # Stream output to a per-service log buffer
        log_name = f"Service: {name}"
        if log_name not in global_logs.buffers:
            global_logs.buffers[log_name] = ""

        def _drain():
            data = proc.readAllStandardOutput().data().decode("utf-8", errors="replace")
            for line in data.splitlines():
                if line.strip():
                    global_logs.append(log_name, line)
        proc.readyReadStandardOutput.connect(_drain)
        proc.finished.connect(lambda code, _s: global_logs.append(
            log_name, f"[exited with code {code}]"))

        global_logs.append("System Log", f"[SERVICE] starting {name}: {cmd}")
        from PySide6.QtCore import QProcess as _QP927  # 927: no CDP fd leak
        _upp927 = _QP927.UnixProcessParameters()
        _upp927.flags = _QP927.UnixProcessFlag.CloseFileDescriptors
        proc.setUnixProcessParameters(_upp927)
        proc.start("/bin/bash", ["-c", cmd])
        self._procs[name] = proc
        self._rebuild_menu()

    def _stop_service(self, name):
        proc = self._procs.get(name)
        if not proc:
            return
        try:
            proc.terminate()
            if not proc.waitForFinished(2000):
                proc.kill()
        except Exception as e:
            global_logs.append("System Log", f"[SERVICE] {name} stop error: {e}")
        global_logs.append("System Log", f"[SERVICE] stopped {name}")
        self._procs.pop(name, None)
        self._rebuild_menu()

    def _restart_service(self, svc):
        name = svc["name"]
        if name in self._procs:
            self._stop_service(name)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(400, lambda: self._start_service(svc))
