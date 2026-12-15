"""The server preset dropdown in the agent titlebar."""

from panel_driver import run_case


def test_the_titlebar_preset_dropdown(tmp_path):
    r = run_case("preset_combo", tmp_path)
    a, b = "Qwen3.8-27B-UD-Q4_K_XL MTP 96k kv-q8", "Qwen3.8-27B-UD-Q4_K_XL MTP vision 72k kv-q8"
    assert sorted(r["names"]) == sorted([a, b])
    assert r["picked"] == {"setting": b, "settings_combo": b}
    assert r["followed"] == a
    assert "\u2026" in r["elided"] and r["elided"].startswith("Q") and r["elided"].endswith("q8")
    assert r["wide"]
