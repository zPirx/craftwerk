"""Global mouse-wheel event filter installer.

Extracted from shared.py in patch 13b. The WheelDelayFilter import from
the components package stays deferred inside the function to avoid a
circular import (components imports from this package).
"""

def _install_wheel_filter_globally(root_widget, app_config):
    """[polish-r3-wheel] Walk every descendant of root_widget and install
    the WheelDelayFilter on widgets whose wheel events typically hijack
    a surrounding scroll area. Widgets with property("no_wheel_delay")
    set to True are skipped."""
    from PySide6.QtWidgets import (
        QSpinBox, QDoubleSpinBox, QComboBox, QSlider,
        QPlainTextEdit, QTextEdit, QWidget,
    )
    from dev_center.ui_qt.components import WheelDelayFilter
    flt = WheelDelayFilter(app_config.settings if hasattr(app_config, "settings") else app_config)
    # Anchor the filter on the root so it's not garbage-collected
    if not hasattr(root_widget, "_wheel_filters"):
        root_widget._wheel_filters = []
    root_widget._wheel_filters.append(flt)

    targets = (QSpinBox, QDoubleSpinBox, QComboBox, QSlider,
               QPlainTextEdit, QTextEdit)
    for w in root_widget.findChildren(QWidget):
        if not isinstance(w, targets):
            continue
        if bool(w.property("no_wheel_delay")):
            continue
        w.installEventFilter(flt)
