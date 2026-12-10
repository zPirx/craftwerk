"""Settings > Measured on this machine, in the real window: the preview, apply, and an agent run's continuation."""
from panel_driver import run_case


def test_the_bench_section_in_the_window(tmp_path):
    r = run_case("bench_section", tmp_path)
    assert r["unmeasured"] == "max not measured with these settings" and r["initial"] == "measured max 118k"
    assert r["over"] == ["measured max 118k - above it, the server may not start", True]
    assert r["rows"] == 2
    assert r["applied"] == [229376, 6, "measured max 230k", False]
    assert r["restart_model"] == "bench-a" and r["send_enabled_while_running"] is False
    assert r["sent"] and r["sent"][0].startswith("[benchmark result]\nBenchmark of bench-a (measure):")
