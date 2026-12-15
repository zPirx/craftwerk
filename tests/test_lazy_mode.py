"""The lazy_mode launch parameter: Settings shows it, the command carries it, and a benchmark row records it."""

from craftwerk import bench
from craftwerk.ui_qt.shared import model_overrides as mo


def test_lazy_mode_is_a_launch_parameter_the_bench_records():
    spec = [s for s in mo.PARAM_SPECS if s[1] == "lazy_mode"]
    assert spec and spec[0][2] == "combo" and spec[0][3] == ["auto", "on", "off"]
    assert "lazy_mode" in bench.SETTING_KEYS
    assert bench.settings_of({"lazy_mode": "off", "temp": 0.6}) == {"lazy_mode": "off"}
    c = bench.configs(
        [
            {
                "preset": "p",
                "settings": {"lazy_mode": "off"},
                "n_ctx_fit": 9000,
                "fills": [],
                "ts": "2026-12-11T02:00:00+01:00",
            }
        ]
    )
    assert bench.cells(c[0])[4] == "lazy mode off"


def test_the_command_carries_the_lazy_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(mo, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(mo, "TMP_DIR", tmp_path / "tmp")
    (tmp_path / "p.yaml").write_text(
        "model_name: p\nserver_command_template: 'srv --lazy-mode {lazy_mode}'\n"
        "server_parameters: {lazy_mode: {default: 'off'}}\n"
    )
    assert mo.render_command("p") == "srv --lazy-mode off"
