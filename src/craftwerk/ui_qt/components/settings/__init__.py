"""Settings panel — global preferences UI.

The panel core lives here; each section is built by a mixin in its own module: ui, server, agent, gpu and system.
"""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
from qtflex import cap_widths

from craftwerk.ui_qt.shared import theme
from craftwerk.ui_qt.components.settings.ui import UserInterfaceMixin
from craftwerk.ui_qt.components.settings.server import ServerMixin
from craftwerk.ui_qt.components.settings.agent import AgentMixin
from craftwerk.ui_qt.components.settings.system import SystemMixin
from craftwerk.ui_qt.components.settings.gpu import GpuMixin
from craftwerk.monaco_assets import MONACO_TIMEOUT_S, MONACO_URL, install_monaco  # noqa: F401 - one fetch, shared


class SettingsPanel(UserInterfaceMixin, ServerMixin, AgentMixin, SystemMixin, GpuMixin, QWidget):
    # Result of an async GPU apply. (ok: bool, msg: str)
    # Used to marshal subprocess outcomes back to the UI thread.
    _gpu_apply_result = Signal(bool, str)
    _monaco_download_result = Signal(str, str)  # (html path, error) from the download thread

    def __init__(self, app_config, apply_style_cb):
        super().__init__()
        self.app_config = app_config
        self.apply_style_cb = apply_style_cb

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet(f"QScrollArea {{ border: none; background: {theme.EDITOR_BG}; }}")

        self.container = QWidget()
        self.container.setObjectName("settingsContainer")
        self.container.setStyleSheet(f"#settingsContainer {{ background: {theme.EDITOR_BG}; }}")
        self.layout = QVBoxLayout(self.container)
        self.layout.setSpacing(15)
        self.layout.setContentsMargins(20, 20, 20, 20)

        self.scroll_area.setWidget(self.container)
        main_layout.addWidget(self.scroll_area)

        self.build_user_interface_section()
        self.build_llm_server_section()
        self.build_agent_section()
        self.build_gpu_section()
        self.build_shutdown_section()
        self.build_debug_section()

        self.layout.addStretch()
        self._fit_widths()
        # guard EVERY wheel-hijacking child (the old two-class
        # whitelist missed sliders + the command preview). StrongFocus =
        # the wheel can never grab focus; a click engages the widget.
        from PySide6.QtWidgets import QComboBox, QSpinBox, QDoubleSpinBox, QSlider, QPlainTextEdit, QAbstractScrollArea
        from PySide6.QtCore import Qt as _Qt

        _guard = (
            self.findChildren(QComboBox)
            + self.findChildren(QSpinBox)
            + self.findChildren(QDoubleSpinBox)
            + self.findChildren(QSlider)
            + self.findChildren(QPlainTextEdit)
        )
        for widget in _guard:
            widget.setFocusPolicy(_Qt.FocusPolicy.StrongFocus)
            widget.installEventFilter(self.wheel_filter)
            if isinstance(widget, QAbstractScrollArea):
                widget.viewport().installEventFilter(self.wheel_filter)

    def create_section(self, title):
        box = QWidget()
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0, 0, 0, 0)

        toggle_btn = QPushButton(f"▼ {title}")
        toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        toggle_btn.setStyleSheet(
            f"text-align: left; font-weight: normal; color: {theme.LINK_ALT}; border: none; font-size: 12px; padding: 5px 0;"
        )
        toggle_btn.setCheckable(True)
        # restore persisted collapse state (keyed by section title)
        _coll = self.app_config.settings.get("settings_collapsed", {}) if self.app_config else {}
        _open = bool(_coll.get(title, True)) if isinstance(_coll, dict) else True
        toggle_btn.setChecked(_open)

        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(15, 5, 5, 15)

        box_layout.addWidget(toggle_btn)
        box_layout.addWidget(content_widget)

        def _on_toggle(checked, w=content_widget, btn=toggle_btn, t=title):
            self._fold_guarded(w, checked, btn, t, key=t)

        toggle_btn.toggled.connect(_on_toggle)
        self._fold_guarded(content_widget, _open, toggle_btn, title)  # apply restored state; only a click saves it
        self.layout.addWidget(box)

        line = QWidget()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {theme.HAIRLINE};")
        self.layout.addWidget(line)

        return content_layout

    def _restore_scroll_pos(self):
        try:
            v = int(self.app_config.settings.get("settings_scroll_pos", 0)) if self.app_config else 0
            self.scroll_area.verticalScrollBar().setValue(v)
        except Exception:
            pass

    def _save_scroll_pos(self):
        try:
            if self.app_config:
                self.app_config.settings["settings_scroll_pos"] = int(self.scroll_area.verticalScrollBar().value())
                self.app_config.save()
        except Exception:
            pass

    def _fit_widths(self):
        """Cap inputs so none stretches across a wide panel, wrap long notes, and let the preset combo shrink below
        its longest preset name: the panel then narrows to its narrowest grid instead of its widest row."""
        from PySide6.QtWidgets import QComboBox, QSlider, QAbstractSpinBox, QLineEdit

        cap_widths(self.container, {QComboBox: 380, QSlider: 360, QAbstractSpinBox: 150, QLineEdit: 480})
        for cls, floor in ((QSlider, 180), (QLineEdit, 240)):  # aligned left, a widget takes its own size hint
            for w in self.container.findChildren(cls):
                if isinstance(w.parentWidget(), (QAbstractSpinBox, QComboBox)):
                    continue  # the editor inside a spin box or a combo follows its control
                if w.minimumWidth() < floor <= w.maximumWidth():
                    w.setMinimumWidth(floor)
        self.model_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model_combo.setMinimumContentsLength(20)
        for lab in self.container.findChildren(QLabel):
            if len(lab.text()) > 60 and not lab.wordWrap():
                lab.setWordWrap(True)

    def _fold_guarded(self, container, checked, btn, title, key=None):
        """Open or close one fold, painting held off until its relayout lands; key saves it in settings_collapsed.
        The layout completes through a posted LayoutRequest, so a synchronous re-enable paints at squeezed geometry;
        singleShot(0) runs after the posted events and is the fence."""
        top = self.window() or self
        top.setUpdatesEnabled(False)
        try:
            container.setVisible(checked)
            btn.setText(("▼ " if checked else "▶ ") + title)
            if key is not None and self.app_config:
                d = self.app_config.settings.setdefault("settings_collapsed", {})
                if d.get(key) != checked:
                    d[key] = checked
                    self.app_config.save()
        finally:
            QTimer.singleShot(0, lambda t=top: (t.setUpdatesEnabled(True), t.update()))

    def _mini_fold_1044(self, title, key, content, default=True):
        """house ▶/▼ fold (create_section style, no frame), state in settings_collapsed."""
        btn = QPushButton()
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            f"text-align: left; font-weight: normal; color: {theme.FG_MUTE}; border: none; font-size: 12px; padding: 4px 0;"
        )
        btn.setCheckable(True)
        _c = self.app_config.settings.get("settings_collapsed", {}) if self.app_config else {}
        _open = bool(_c.get(key, default)) if isinstance(_c, dict) else default
        btn.setChecked(_open)
        content.setVisible(_open)
        btn.setText(("▼ " if _open else "▶ ") + title)

        def _t(checked, w=content, b=btn, t=title, k=key):
            self._fold_guarded(w, checked, b, t, key=k)

        btn.toggled.connect(_t)
        return btn
