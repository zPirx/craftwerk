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

from dev_center.ui_qt.shared import global_logs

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
        import time
        if event.type() == QEvent.Type.Enter:
            self.enter_times[id(obj)] = time.time()
        elif event.type() == QEvent.Type.Leave:
            self.enter_times.pop(id(obj), None)
        elif event.type() == QEvent.Type.Wheel:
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
        self.setPage(MonacoPage(self))

    def contextMenuEvent(self, event):
        # Accept event to prevent PySide6's default right-click menu,
        # allowing Monaco's internal DOM menu to function.
        event.accept()
