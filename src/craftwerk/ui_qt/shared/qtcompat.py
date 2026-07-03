"""qtcompat: minimal Qt-binding shim. Tries PySide6, PySide2, PyQt6, PyQt5.
Re-exports only the symbols the responsive widgets use. Zero third-party deps -
self-contained (not qtpy) since the surface is tiny. Signal is normalized across
PySide (Signal) and PyQt (pyqtSignal)."""
_BINDINGS = ("PySide6", "PySide2", "PyQt6", "PyQt5")
_err = None
for _name in _BINDINGS:
    try:
        _qtw = __import__(_name + ".QtWidgets", fromlist=["x"])
        _qtc = __import__(_name + ".QtCore", fromlist=["x"])
        QT_BINDING = _name
        break
    except ImportError as e:
        _err = e
else:
    raise ImportError("qtcompat: no Qt binding found (%s): %s" % (_BINDINGS, _err))

QWidget = _qtw.QWidget
QHBoxLayout = _qtw.QHBoxLayout
QPushButton = _qtw.QPushButton
QSizePolicy = _qtw.QSizePolicy
QMenu = _qtw.QMenu
QHeaderView = _qtw.QHeaderView
QTreeView = _qtw.QTreeView
QHeaderView = _qtw.QHeaderView
QTreeView = _qtw.QTreeView
QHeaderView = _qtw.QHeaderView
QTreeView = _qtw.QTreeView
QHeaderView = _qtw.QHeaderView
QTreeView = _qtw.QTreeView
Qt = _qtc.Qt
Signal = getattr(_qtc, "Signal", None) or _qtc.pyqtSignal
