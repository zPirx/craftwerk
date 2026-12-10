"""Settings > Measured on this machine, in the real window: the preview, apply, and an agent run's continuation."""
from panel_driver import run_case


def test_the_bench_section_in_the_window(tmp_path):
    r = run_case("bench_section", tmp_path)
    assert r["unmeasured"] == "max ?" and r["initial"] == "max 118k"
    assert r["over"] == ["max 118k", True]
    assert r["rows"] == 2
    assert r["applied"] == [229376, 6, "max 230k", False]
    assert r["restart_model"] == "bench-a" and r["send_enabled_while_running"] is False
    assert r["sent"] and r["sent"][0].startswith("[benchmark result]\nBenchmark of bench-a (measure):")


def test_an_empty_list_names_the_presets_measured_instead(qapp):
    from craftwerk.ui_qt.components.bench_section import empty_text, fit_text
    rows = [{"preset": "q4 112k"}, {"preset": "q4 112k"}, {"preset": "q4 224k"}]
    assert empty_text("q3", rows) == ("no measurements of this preset on this machine yet - measured here: "
                                      "q4 112k (2); q4 224k (1)")
    assert empty_text("q3", []) == "no measurements of this preset on this machine yet"
    text, over, tip = fit_text(119296, 150000)
    assert (text, over) == ("max 116k", True) and "may not start" in tip
