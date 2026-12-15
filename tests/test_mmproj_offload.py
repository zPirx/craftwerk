"""The vision encoder's place: mmproj_offload puts it on the GPU or keeps it on the CPU, from Settings."""

from craftwerk import bench
from craftwerk.ui_qt.shared import model_overrides as mo

CPU = "srv --mmproj /m.gguf --no-mmproj-offload --ctx-size 8"


def test_a_preset_with_an_encoder_gets_the_switch_with_its_template_default():
    assert mo.base_defaults({"server_command_template": CPU})["mmproj_offload"] == "off"
    assert mo.base_defaults({"server_command_template": "srv --mmproj /m.gguf"})["mmproj_offload"] == "on"
    assert "mmproj_offload" not in mo.base_defaults({"server_command_template": "srv"})
    assert any(s[1] == "mmproj_offload" for s in mo.PARAM_SPECS) and "mmproj_offload" in bench.SETTING_KEYS


def test_the_switch_renders_the_offload_flag(tmp_path, monkeypatch):
    monkeypatch.setattr(mo, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(mo, "TMP_DIR", tmp_path / "tmp")
    (tmp_path / "p.yaml").write_text(f"model_name: p\nserver_command_template: '{CPU}'\n")
    assert mo.render_command("p") == CPU
    assert mo.render_command("p", params={"mmproj_offload": "on"}) == "srv --mmproj /m.gguf --ctx-size 8"
    gpu = {"server_command_template": "srv --mmproj /m.gguf --ctx-size 8"}
    assert mo.render_command("p", gpu, {"mmproj_offload": "off"}) == CPU
    assert mo.render_command("p", params={"mmproj_offload": "on", "vision": "off"}) == "srv --ctx-size 8"


def test_a_row_of_the_encoder_on_the_cpu_matches_the_rows_before_the_switch():
    assert bench.settings_of({"vision": "on", "mmproj_offload": "off"}) == {"vision": "on"}
    assert bench.settings_of({"vision": "on", "mmproj_offload": "on"}) == {"vision": "on", "mmproj_offload": "on"}
    assert bench.settings_of({"vision": "off", "mmproj_offload": "on"}) == {"vision": "off"}
