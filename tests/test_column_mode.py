"""Per-panel column layout: auto fits columns to contents, manual is the default and leaves widths alone."""

from PySide6.QtWidgets import QHeaderView, QMenu, QTreeWidget

from craftwerk.ui_qt.shared import column_mode


class _Cfg:
    def __init__(self):
        self.settings, self.saved = {}, 0

    def save(self):
        self.saved += 1


def _tree():
    t = QTreeWidget()
    t.setColumnCount(3)
    return t


def _modes(t):
    return [t.header().sectionResizeMode(i) for i in range(3)]


def test_manual_is_the_default_and_changes_nothing(qapp):
    cfg, t = _Cfg(), _tree()
    before = _modes(t)
    column_mode.start(t, "p", lambda: cfg)
    assert column_mode.mode_for(cfg.settings, "p") == "manual" and _modes(t) == before


def test_auto_is_stored_per_panel_and_applied(qapp):
    cfg, t, other = _Cfg(), _tree(), _tree()
    column_mode.set_column_mode(t, "p", lambda: cfg, "auto")
    R = QHeaderView.ResizeMode
    assert _modes(t) == [R.Stretch, R.ResizeToContents, R.ResizeToContents]
    assert cfg.settings["column_mode"] == {"p": "auto"} and cfg.saved == 1
    column_mode.start(other, "q", lambda: cfg)
    assert _modes(other)[1] != R.ResizeToContents
    again = _tree()
    column_mode.start(again, "p", lambda: cfg)
    assert _modes(again)[1] == R.ResizeToContents
    column_mode.set_column_mode(t, "p", lambda: cfg, "manual")
    assert _modes(t) == [R.Interactive] * 3


def test_menu_actions_reflect_and_set_the_mode(qapp):
    cfg, t = _Cfg(), _tree()
    m = QMenu()
    column_mode.add_mode_actions(m, t, "p", lambda: cfg)
    acts = [a for a in m.actions() if a.isCheckable()]
    assert [a.text() for a in acts] == list(column_mode.MODES.values())
    assert [a.isChecked() for a in acts] == [False, True]
    acts[0].trigger()
    assert column_mode.mode_for(cfg.settings, "p") == "auto"


def test_a_missing_config_never_raises(qapp):
    t = _tree()
    column_mode.start(t, "p", lambda: None)
    column_mode.set_column_mode(t, "p", lambda: None, "auto")
    column_mode.install_column_mode(t, "p", lambda: None)
