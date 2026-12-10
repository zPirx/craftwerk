"""Per-panel column layout: auto fits every column to its contents and stretches the first; manual leaves the
widths to the user (the default, and what every panel did before). One header menu entry pair, one stored dict.
"""
from PySide6.QtGui import QActionGroup, QCursor
from PySide6.QtWidgets import QHeaderView, QMenu

from craftwerk.ui_qt.shared import theme

MODES = {"auto": "Fit columns to contents", "manual": "Set widths by hand"}
KEY = "column_mode"  # {panel_id: mode}, a craftwerk host key


def mode_for(settings, panel_id):
    """The stored mode of one panel, else manual."""
    v = ((settings or {}).get(KEY) or {}).get(panel_id)
    return v if v in MODES else "manual"


def apply_column_mode(tree, mode):
    """auto: the first column stretches, the rest fit their contents; manual: every column is user-sized."""
    hh = tree.header()
    for i in range(hh.count()):
        if mode == "auto":
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch if i == 0
                                    else QHeaderView.ResizeMode.ResizeToContents)
        else:
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)


def set_column_mode(tree, panel_id, config_fn, mode):
    """Store one panel's mode and apply it now."""
    cfg = config_fn()
    if cfg is not None:
        d = dict(cfg.settings.get(KEY) or {})
        d[panel_id] = mode
        cfg.settings[KEY] = d
        cfg.save()
    apply_column_mode(tree, mode)


def add_mode_actions(menu, tree, panel_id, config_fn):
    """Append the two modes, the current one checked, to a header menu a panel already builds."""
    cfg = config_fn()
    cur = mode_for(cfg.settings if cfg is not None else {}, panel_id)
    menu.addSeparator()
    group = QActionGroup(menu)
    for mode, label in MODES.items():
        a = menu.addAction(label)
        a.setCheckable(True)
        a.setChecked(mode == cur)
        group.addAction(a)
        a.triggered.connect(lambda _=False, m=mode: set_column_mode(tree, panel_id, config_fn, m))


def start(tree, panel_id, config_fn):
    """Apply a stored auto mode once the columns exist; manual changes nothing, so today's widths stand."""
    cfg = config_fn()
    if cfg is not None and mode_for(cfg.settings, panel_id) == "auto":
        apply_column_mode(tree, "auto")


def install_column_mode(tree, panel_id, config_fn):
    """Give a header with no menu of its own a menu holding the two modes, and apply the stored one."""
    hh = tree.header()
    hh.setContextMenuPolicy(hh.contextMenuPolicy().CustomContextMenu)

    def _menu(_pos):
        m = QMenu(tree)
        m.setStyleSheet(f"background-color: {theme.EDITOR_BG}; color: {theme.EDITOR_FG}; "
                        f"border: 1px solid {theme.HAIRLINE};")
        add_mode_actions(m, tree, panel_id, config_fn)
        m.exec(QCursor.pos())
    hh.customContextMenuRequested.connect(_menu)
    start(tree, panel_id, config_fn)
