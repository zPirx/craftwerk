"""The vision switch, the one command renderer, and Settings overrides reaching the engine's server view."""
import yaml


def _home(monkeypatch, tmp_path):
    from craftwerk.ui_qt.shared import model_overrides as mo, read_cap
    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(mo, "MODELS_DIR", d)
    monkeypatch.setattr(mo, "TMP_DIR", d / "tmp")
    monkeypatch.setattr(read_cap, "MODELS_DIR", d)
    read_cap._cache.clear()
    data = {"model_name": "p", "mmproj_path": "/m/mm.gguf",
            "server_command_template": "srv --model x --mmproj {mmproj_path} --no-mmproj-offload --ctx-size {n_ctx} "
                                       "--port {port}",
            "server_parameters": {"n_ctx": {"default": 1000}, "port": {"default": 8080}, "vision": {"default": "on"}}}
    (d / "p.yaml").write_text(yaml.safe_dump(data))
    return mo, read_cap


def test_the_vision_switch_drops_the_projector(monkeypatch, tmp_path):
    mo, _ = _home(monkeypatch, tmp_path)
    assert "--mmproj /m/mm.gguf --no-mmproj-offload" in mo.render_command("p")
    mo.save_override("p", {"vision": "off"})
    cmd = mo.render_command("p")
    assert "mmproj" not in cmd and cmd.endswith("--ctx-size 1000 --port 8080")


def test_an_override_reaches_the_server_view(monkeypatch, tmp_path):
    mo, read_cap = _home(monkeypatch, tmp_path)
    assert read_cap.active_model_server({"llm_model": "p"})["context_hard_limit"] == 1000
    mo.save_override("p", {"n_ctx": 229376})
    assert read_cap.active_model_server({"llm_model": "p"})["context_hard_limit"] == 229376
