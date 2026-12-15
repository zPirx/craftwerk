"""The highlight colour: a craftwerk-owned global key; one call recolours the palette and every stylesheet."""

from agentkern.config import GLOBAL_KEYS, key_default

from craftwerk.ui_qt.shared import theme


def test_keys_are_craftwerk_owned_and_global():
    for k in ("highlight_color", "button_size", "scrollbar_size"):
        assert k in GLOBAL_KEYS
    assert key_default("scrollbar_size") == 9 and theme.elem_px("scrollbar_size", {}) == 9


def test_highlight_color_reads_only_a_hex():
    assert theme.highlight_color({}) == theme.SELECT_BG_DEFAULT
    assert theme.highlight_color({"highlight_color": "red"}) == theme.SELECT_BG_DEFAULT
    assert theme.highlight_color({"highlight_color": "#AA3311"}) == "#aa3311"


def test_apply_recolours_everything_and_back(qapp):
    from PySide6.QtWidgets import QWidget

    styled = QWidget()
    styled.setStyleSheet(f"QTreeWidget::item:selected {{ background: {theme.SELECT_BG}; }}")
    try:
        assert theme.apply_highlight(qapp, "#aa3311") >= 1
        assert "#aa3311" in styled.styleSheet() and theme.SELECT_BG_DEFAULT not in styled.styleSheet()
        assert theme.SELECT_BG == "#aa3311"
        late = QWidget()
        late.setStyleSheet(f"background: {theme.SELECT_BG_DEFAULT};")  # built from the old default
        theme.apply_highlight(qapp, "#22aa44")
        assert "#22aa44" in styled.styleSheet() and "#22aa44" in late.styleSheet()
    finally:
        theme.apply_highlight(qapp, theme.SELECT_BG_DEFAULT)
    assert theme.SELECT_BG == theme.SELECT_BG_DEFAULT and theme.SELECT_BG_DEFAULT in styled.styleSheet()
