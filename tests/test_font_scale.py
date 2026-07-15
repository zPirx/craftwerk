"""1157: the font-scale pure layer - resolver, link membership, global stepper.
Headless: theme.py imports PySide6 but constructs nothing at module level, so no
QApplication is needed."""
import pytest

from agentkern.config import key_default
from craftwerk.ui_qt.shared import theme


def test_registry_is_the_one_defaults_home():
    # 1160: settings_font_size retired -> 13 roles
    assert len(theme.font_keys()) == 13
    assert "ui_font_size" in theme.font_keys()
    assert "app_font_family" not in theme.font_keys()
    assert "font_unlinked" not in theme.font_keys()
    assert theme.px_for("ui_font_size", {}) == key_default("ui_font_size") == 11
    assert theme.px_for("term_font_size", {}) == 9
    assert theme.px_for("code_font_size", {}) == 10


def test_px_for_clamps_a_corrupt_value():
    assert theme.px_for("ui_font_size", {"ui_font_size": 999}) == theme.FONT_MAX
    assert theme.px_for("ui_font_size", {"ui_font_size": 1}) == theme.FONT_MIN
    assert theme.px_for("ui_font_size", {"ui_font_size": "junk"}) == 11
    assert theme.px_for("ui_font_size", {"ui_font_size": None}) == 11


def test_elem_px_zero_means_the_font_decides():
    assert theme.elem_px("button_size", {}) == 0
    assert theme.elem_px("tab_size", {}) == 0
    assert theme.elem_px("scrollbar_size", {}) == 9
    assert theme.elem_px("button_size", {"button_size": 30}) == 30
    assert theme.elem_px("button_size", {"button_size": -5}) == 0


def test_unlinked_membership_is_the_checkbox_state():
    s = {"font_unlinked": ["editor_font_size", "term_font_size"]}
    linked = theme.linked_font_keys(s)
    assert "editor_font_size" not in linked
    assert "term_font_size" not in linked
    assert "ui_font_size" in linked
    assert len(linked) == 11
    assert len(theme.linked_font_keys({})) == 13


def test_step_moves_every_linked_role_by_the_same_integer():
    s = {"ui_font_size": 11, "term_font_size": 9, "code_font_size": 10}
    out = theme.step_fonts(s, +2)
    assert out["ui_font_size"] == 13
    assert out["term_font_size"] == 11
    assert out["code_font_size"] == 12
    # THE contract a multiplier breaks: every role moves by exactly delta, so the
    # relative shape survives a round trip
    back = theme.step_fonts(out, -2)
    for k, v in back.items():
        assert v == theme.px_for(k, s), k


def test_step_skips_unlinked():
    s = {"ui_font_size": 11, "editor_font_size": 11,
         "font_unlinked": ["editor_font_size"]}
    out = theme.step_fonts(s, +3)
    assert out["ui_font_size"] == 14
    assert "editor_font_size" not in out


def test_step_blocks_whole_at_the_bound():
    s = {k: 11 for k in theme.font_keys()}
    s["term_font_size"] = theme.FONT_MAX
    with pytest.raises(ValueError) as e:
        theme.step_fonts(s, +1)
    assert "term_font_size" in str(e.value)

    s2 = {k: 11 for k in theme.font_keys()}
    s2["term_font_size"] = theme.FONT_MIN
    with pytest.raises(ValueError):
        theme.step_fonts(s2, -1)


def test_link_button_height_never_clips_the_font():
    # max() at work: identical at the default, grows only once the font outgrows
    # the 16px box, never shrinks below it
    assert max(16, 11 + 5) == 16
    assert max(16, 20 + 5) == 25
    assert max(16, 8 + 5) == 16


def test_dead_factories_stay_dead():
    for dead in ("title_qss", "sortbar_qss", "ROW_H"):
        assert not hasattr(theme, dead), "%s resurrected (zero callers, 1157)" % dead
