"""Reusable Qt worker-thread primitives for ui_qt (extracted patch309/D2a).

Home of _StoreScanThread — the generic off-GUI-thread seam (patch300). Lives
here, not in agent_controller, so components (file_tree, panel_base) import it
without importing the controller (the latent circular import D2a removes)."""
from PySide6.QtCore import QThread as _QThread78, Signal as _Signal78


class _StoreScanThread(_QThread78):
    """patch300: THE generic off-GUI-thread seam. Runs a pure-read scan_fn on a
    worker thread, emits its result to the main thread where apply_fn renders it.
    No business logic lives here — it is the marshalling boundary only, so every
    future module (Phase D2 replay/extraction) threads store work the SAME way:
    one primitive, not a new QThread subclass per operation (§6 one-algorithm).

    scan_fn(): pure read, returns any object (must not touch Qt).
    The caller connects .scanned to a main-thread slot/lambda that does the GUI
    mutation. Latest-wins is the caller's concern (pass a seq via the lambda)."""
    scanned = _Signal78(object)

    def __init__(self, scan_fn, parent=None):
        super().__init__(parent)
        self._scan_fn = scan_fn

    def run(self):
        try:
            result = self._scan_fn()
        except Exception:
            result = None
        try:
            self.scanned.emit(result)
        except Exception:
            pass
