"""UI-side log routing.

Extracted from shared.py in patch 13b. Defines the LogManager class
only; the global_logs singleton is created in the package __init__.
"""

from PySide6.QtCore import QObject, Signal

class LogManager(QObject):
    log_updated = Signal(str, str)
    TRACE_SELECTION = False  # patch137: gate [SEL-TRACE] spam
    def __init__(self):
        super().__init__()
        self.buffers = {
            "System Log": "[SYSTEM] Dev-Center initialized.\n",
            "Execution Output": "",
            "Agent Shell": "",
            "LLM Server Log": "",
            "Frontend (vite)": "",
            "Backend (uvicorn)": ""
        }
    def append(self, log_name, text):
        if log_name not in self.buffers: self.buffers[log_name] = ""
        self.buffers[log_name] += text + "\n"
        self.log_updated.emit(log_name, text)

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
            from dev_center.core import debug as _dbg
            _dbg.log("selection", str(text))
        except Exception:
            pass
