"""The vision switch beside a preset dropdown: in the agent panel's header and in the Settings preset row. Each
mirrors the vision launch parameter of the selected preset, the one place the value lives, so all of them always
agree. A switch while the server runs offers its restart, since llama-server loads or drops its image encoder
only at start."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QMessageBox

from craftwerk import bench
from craftwerk.ui_qt.shared import theme

TIP_ON = "Vision on: the server loads the image encoder (--mmproj), so the agent reads images."
TIP_OFF = "Vision off: the server starts without the image encoder; its memory goes to context instead."
TIP_NONE = "This preset loads no image encoder."


class VisionToggle(QCheckBox):
    def __init__(self, settings_panel, parent=None):
        super().__init__("vision", parent)
        self.sp = settings_panel
        self._bound = None
        self.setStyleSheet(f"QCheckBox {{ color: {theme.FG_MUTE}; font-size: 11px; }}")
        self.setMinimumWidth(self.sizeHint().width())  # in a narrow header the preset dropdown elides first
        self.clicked.connect(self._flip)
        settings_panel.model_combo.currentTextChanged.connect(lambda *_: self.sync())
        self.sync()

    def source(self):
        """The vision checkbox of Settings > Launch parameters, once it is built."""
        pair = (getattr(self.sp, "_param_widgets", None) or {}).get("vision")
        return pair[1] if pair else None

    def sync(self):
        src = self.source()
        if src is not None and self._bound is not src:
            src.stateChanged.connect(lambda *_: self.sync())
            self._bound = src
        declared = src is not None and src.isEnabled()
        self.setEnabled(declared)
        self.blockSignals(True)
        self.setChecked(bool(declared and src.isChecked()))
        self.blockSignals(False)
        self.setToolTip((TIP_ON if self.isChecked() else TIP_OFF) if declared else TIP_NONE)

    def _flip(self, checked):
        src = self.source()
        if src is None or not src.isEnabled():
            return
        src.setChecked(checked)  # Settings saves it as the preset's value, as a click there would
        name = self.sp._combo_base_name()
        if bench.live_servers() and self.sp.app_config.settings.get("llm_model", "") == name:
            ask = (
                f"The server loads or drops its image encoder only when it starts. Restart it now with vision "
                f"{'on' if checked else 'off'}?"
            )
            if QMessageBox.question(self, "Vision", ask) == QMessageBox.StandardButton.Yes:
                restart(name)


def restart(name):
    from craftwerk.ui_qt.shared import llm_manager

    llm_manager.stop_server()
    QTimer.singleShot(500, lambda: llm_manager.start_server(name))
