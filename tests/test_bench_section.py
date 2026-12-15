"""Settings > Measured on this machine, in the real window: the table, the preview, apply, and an agent run's
continuation."""

from panel_driver import run_case


def test_the_bench_section_in_the_window(tmp_path):
    r = run_case("bench_section", tmp_path)
    lbl, status, table_shown = r["unmeasured"]
    assert lbl == "max ?" and status.startswith("bench-a is not measured on this machine yet") and not table_shown
    assert r["initial"] == "max 118k"
    # the selected preset's combinations first, newest first, and the one Settings holds now marked
    assert r["table"] == [["bench-a", "6", "230k"], ["▶ bench-a", "0", "118k"], ["bench-b", "6", "230k"]]
    assert r["only"] == 2
    assert r["over"] == ["max 118k", True]
    assert r["apply_before"] is False  # nothing selected yet
    n_ctx, layers, lbl, over, first, status = r["applied"]
    assert [n_ctx, layers, lbl, over] == [229376, 6, "max 230k", False]
    assert first == "▶ bench-a" and "marks the settings it has now" in status
    assert r["restart_model"] == "bench-a" and r["send_enabled_while_running"] is False
    assert r["sent"] and r["sent"][0].startswith("[benchmark result]\nBenchmark of bench-a (measure):")


def test_the_status_line_says_whether_the_preset_and_its_settings_are_measured(qapp):
    from craftwerk.ui_qt.components.bench_section import fit_text, status_text

    combos = [{"preset": "q4", "settings": {"n_cpu_moe": "0"}}, {"preset": "q4", "settings": {"n_cpu_moe": "6"}}]
    assert status_text("q3", combos, {}).startswith("q3 is not measured on this machine yet")
    assert status_text("q4", combos, {"n_cpu_moe": "6"}).startswith("q4: 2 setting combination(s) measured")
    assert status_text("q4", combos, {"n_cpu_moe": "12"}).startswith("q4: measured with other settings")
    text, over, tip = fit_text(119296, 150000)
    assert (text, over) == ("max 116k", True) and "may not start" in tip
