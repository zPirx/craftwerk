"""Settings: expert offload per preset, controls greyed for keys a preset lacks, a preset switch reloads them."""

from panel_driver import run_case


def test_moe_offload_setting_and_preset_switch(tmp_path):
    r = run_case("moe_params", tmp_path)
    assert r["a_enabled"] and "--n-cpu-moe 6" in r["a_cmd"]
    assert not r["b_enabled"]
    assert r["b_ctx"] == 50000
    assert r["b_override"] == ["temp"]
