"""UI-side log routing.

Extracted from shared.py in patch 13b. Defines the LogManager class
only; the global_logs singleton is created in the package __init__.
"""

from PySide6.QtCore import QObject, Signal

MAX_BUFFER_CHARS = 2_000_000  # per log; a long session's server log otherwise grows without bound


class LogManager(QObject):
    log_updated = Signal(str, str)
    TRACE_SELECTION = False  # patch137: gate [SEL-TRACE] spam
    def __init__(self):
        super().__init__()
        self.buffers = {
            "System Log": "[SYSTEM] Craftwerk initialized.\n",
            "Execution Output": "",
            "Agent Shell": "",
            "LLM Server Log": "",
            "Frontend (vite)": "",
            "Backend (uvicorn)": ""
        }
    def append(self, log_name, text):
        if log_name not in self.buffers: self.buffers[log_name] = ""
        buf = self.buffers[log_name] + text + "\n"
        if len(buf) > MAX_BUFFER_CHARS:  # keep the newest three quarters, from a line start
            tail = buf[-(MAX_BUFFER_CHARS * 3 // 4):]
            buf = tail[tail.find("\n") + 1:]
        self.buffers[log_name] = buf
        self.log_updated.emit(log_name, text)

    def clear(self, log_name):
        """Empty one log's buffer; the views showing it clear themselves."""
        self.buffers[log_name] = ""

    # patch137: default-OFF selection-trace gate. The [SEL-TRACE]
    # instrumentation (solved the 109-115 explorer-paint arc) routes
    # through here; flip TRACE_SELECTION=True to re-enable. No-op when off.
    def trace(self, log_name, text):
        # patch211: routed through the 'selection' debug channel (Settings ->
        # Debug channels). TRACE_SELECTION kept as a legacy force-on override.
        if self.TRACE_SELECTION:
            self.append(log_name, text)
            return
        try:
            from agentkern import debug as _dbg
            _dbg.log("selection", str(text))
        except Exception:
            pass
