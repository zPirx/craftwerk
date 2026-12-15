"""The Settings panel scales: a narrow panel wraps its grids instead of scrolling sideways, a wide one caps inputs."""

from panel_driver import run_case


def test_the_settings_panel_scales(tmp_path):
    r = run_case("settings_scale", tmp_path)
    assert r["min_width"] <= 700, r["min_width"]
    assert r["switched"] == ["max 117k", False]  # a switch compares the new preset's n_ctx, not the old one's
    assert r["700"]["hbar"] == 0 and r["1000"]["hbar"] == 0
    assert r["inner_editors_fit"]  # no editor inside a spin box grows over its arrows
    assert r["1900"]["columns"] == [3] and min(r["700"]["columns"]) < 3  # every group wide, the widest wrap
    for width in ("1900", "1000"):
        w = r[width]["widest"]
        assert w["QComboBox"] <= 380 and w["QSlider"] <= 360 and w["QAbstractSpinBox"] <= 150, (width, w)
