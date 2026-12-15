"""Global mouse-wheel event filter installer.

The WheelDelayFilter import from the components package stays inside the function, since components imports
from this package.
"""


def _install_wheel_filter_globally(root_widget, app_config):
    """Install the WheelDelayFilter on every descendant of root_widget whose wheel would hijack a surrounding
    scroll area, skipping widgets whose property("no_wheel_delay") is True."""
    from PySide6.QtWidgets import (
        QSpinBox,
        QDoubleSpinBox,
        QComboBox,
        QSlider,
        QPlainTextEdit,
        QTextEdit,
        QWidget,
    )
    from craftwerk.ui_qt.components import WheelDelayFilter

    flt = WheelDelayFilter(app_config.settings if hasattr(app_config, "settings") else app_config)
    # Anchor the filter on the root so it's not garbage-collected
    if not hasattr(root_widget, "_wheel_filters"):
        root_widget._wheel_filters = []
    root_widget._wheel_filters.append(flt)

    targets = (QSpinBox, QDoubleSpinBox, QComboBox, QSlider, QPlainTextEdit, QTextEdit)
    for w in root_widget.findChildren(QWidget):
        if not isinstance(w, targets):
            continue
        if bool(w.property("no_wheel_delay")):
            continue
        w.installEventFilter(flt)
