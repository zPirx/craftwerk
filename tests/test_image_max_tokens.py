"""image_max_tokens caps the tokens of one image: 0 keeps the model's default, any other value is passed on."""

from craftwerk import bench
from craftwerk.ui_qt.shared import model_overrides as mo


def test_the_cap_renders_only_when_set_and_vision_is_on(tmp_path, monkeypatch):
    monkeypatch.setattr(mo, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(mo, "TMP_DIR", tmp_path / "tmp")
    (tmp_path / "p.yaml").write_text("model_name: p\nserver_command_template: 'srv --mmproj /m.gguf --ctx-size 8'\n")
    assert mo.base_defaults({"server_command_template": "srv --mmproj /m"})["image_max_tokens"] == 0
    assert mo.render_command("p") == "srv --mmproj /m.gguf --ctx-size 8"
    assert mo.render_command("p", params={"image_max_tokens": 1024}).endswith(" --image-max-tokens 1024")
    assert "--image-max-tokens" not in mo.render_command("p", params={"image_max_tokens": 1024, "vision": "off"})
    assert bench.settings_of({"vision": "on", "image_max_tokens": 0}) == {"vision": "on"}
    assert bench.settings_of({"vision": "on", "image_max_tokens": 1024})["image_max_tokens"] == "1024"
    c = bench.configs(
        [
            {
                "preset": "p",
                "settings": {"image_max_tokens": "1024"},
                "n_ctx_fit": 9,
                "fills": [],
                "ts": "2026-12-11T02:00:00+01:00",
            }
        ]
    )
    assert bench.cells(c[0])[4] == "image tokens max 1024"
