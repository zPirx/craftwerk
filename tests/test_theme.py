"""Headless test for ui_qt/shared/theme.py (patch484; s16 new-module rule)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
import pytest

@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])

def test_qss_strings(app):
    """test_qss_strings checks the live QSS builders; sortbar_qss is gone since 1157."""
    from craftwerk.ui_qt.shared import theme
    assert "#0d1117" in theme.tree_qss()
    assert "font-size: 13px" in theme.tree_qss(13)

def test_sort_label(app):
    from craftwerk.ui_qt.shared import theme
    assert theme.sort_label("skill", False, False) == "skill"
    assert theme.sort_label("skill", True, False).endswith(theme.ARROW_ASC)
    assert theme.sort_label("skill", True, True).endswith(theme.ARROW_DESC)

def test_hairline_is_1px(app):
    from craftwerk.ui_qt.shared import theme
    assert theme.hairline().height() in (1, 0) or theme.hairline().minimumHeight() <= 1
    assert theme.hairline().maximumHeight() == 1

def test_link_button_default_and_standard(app):
    from craftwerk.ui_qt.shared import theme
    b = theme.link_button("evict")
    assert b.height() <= 16 or b.maximumHeight() == 16
    b2 = theme.link_button("evict", settings={"button_style": "standard"})
    assert b2.maximumHeight() == 16  # standard NOT yet differently sized (deliberate)
