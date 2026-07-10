"""Monaco editor / WebEngine integration.

Extracted from components.py in patch 09. Holds:
  - HTML templates (loaded from ui_qt/assets/ on demand, cached)
  - MonacoPage / MonacoWebView (WebEngine subclasses that route JS
     console messages into the System Log)
  - WheelDelayFilter (utility event filter for non-focused widgets)
"""

from pathlib import Path as _Path_p03

from PySide6.QtCore import QObject, QEvent
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage

from craftwerk.ui_qt.shared import global_logs

def _load_template_p03(name: str) -> str:
    """Read a template file from ui_qt/assets/ once and cache it."""
    tpl_path = _Path_p03(__file__).parent.parent / "assets" / name
    return tpl_path.read_text(encoding="utf-8")


class _TemplateString:
    """Quacks like a str for .format(...). Loads the underlying template
    on first access and caches it. Existing call sites call
    MONACO_EDITOR_TEMPLATE.format(...) -- this preserves that interface."""
    __slots__ = ("_name", "_cached")

    def __init__(self, name: str):
        self._name = name
        self._cached = None

    def _resolve(self) -> str:
        if self._cached is None:
            self._cached = _load_template_p03(self._name)
        return self._cached

    def format(self, *args, **kwargs) -> str:
        return self._resolve().format(*args, **kwargs)

    def __str__(self) -> str:
        return self._resolve()

    def __repr__(self) -> str:
        return f"<_TemplateString {self._name!r}>"


MONACO_EDITOR_TEMPLATE = _TemplateString("monaco_editor.html.tpl")


DIFF_EDITOR_TEMPLATE = _TemplateString("monaco_diff.html.tpl")


class WheelDelayFilter(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.enter_times = {}
    def eventFilter(self, obj, event):
        # 1050 input channel: register once, idempotent
        try:
            from agentkern.debug import register_channel as _rc
            _rc("input", "wheel/focus event-filter trace (patch432/433 probes)")
        except Exception:
            pass
        import time
        if event.type() == QEvent.Type.Enter:
            self.enter_times[id(obj)] = time.time()
        elif event.type() == QEvent.Type.Leave:
            self.enter_times.pop(id(obj), None)
        elif event.type() == QEvent.Type.FocusIn:
            # patch434 PROBE: does clicking a guarded widget focus it?
            try:
                from agentkern.debug import log as _dbg  # 1050 input channel
                _dbg("input", f"[FOCUSIN] {type(obj).__name__}")
            except Exception:
                pass
        elif event.type() == QEvent.Type.Wheel:
            # patch432: click-to-engage. Focused widget scrolls/adjusts
            # itself; an unfocused one FORWARDS the wheel to the enclosing
            # scroll area, so the page keeps scrolling past it. Probe (431)
            # findings: WheelFocus let the wheel grab focus; Enter lands on
            # viewports, killing the old hover timer; consume froze the page.
            from PySide6.QtWidgets import QAbstractScrollArea, QApplication
            target = obj
            _p = obj.parentWidget() if hasattr(obj, "parentWidget") else None
            if _p is not None and isinstance(_p, QAbstractScrollArea) and _p.viewport() is obj:
                target = _p
            # patch433 PROBE v2 (stays until click-to-engage is PROVEN)
            try:
                _fw = QApplication.focusWidget()
                from agentkern.debug import log as _dbg  # 1050 input channel
                _dbg("input",
                           f"[WHEEL2] obj={type(obj).__name__} target={type(target).__name__} "
                           f"target.hasFocus={target.hasFocus()} "
                           f"focusWidget={type(_fw).__name__ if _fw else None} "
                           f"-> {'ENGAGED(scroll widget)' if target.hasFocus() else 'forward to page'}")
            except Exception:
                pass
            _fw2 = QApplication.focusWidget()
            if target.hasFocus() or (_fw2 is not None and target.isAncestorOf(_fw2)):
                return False
            anc = target.parentWidget()
            while anc is not None and not isinstance(anc, QAbstractScrollArea):
                anc = anc.parentWidget()
            if anc is not None:
                try:
                    QApplication.sendEvent(anc.viewport(), event.clone())
                except Exception:
                    pass
            return True
            if obj.hasFocus(): return False
            delay = self.cfg.get("scroll_delay_ms", 150)
            enter_t = self.enter_times.get(id(obj), time.time())
            if (time.time() - enter_t) * 1000 < delay:
                return True # Block scroll
        return False


class MonacoPage(QWebEnginePage):
    """Routes JavaScript console messages to the App's System Log"""
    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID):
        level_name = "INFO"
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.WarningMessageLevel:
            level_name = "WARN"
        elif level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            level_name = "ERROR"

        global_logs.append("System Log", f"[Monaco JS {level_name}] {message} (Line {lineNumber})")


class MonacoWebView(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWebEngineCore import QWebEngineProfile as _WP929  # 929: shared context
        self.setPage(MonacoPage(_WP929.defaultProfile(), self))

    def contextMenuEvent(self, event):
        # Accept event to prevent PySide6's default right-click menu,
        # allowing Monaco's internal DOM menu to function.
        event.accept()
