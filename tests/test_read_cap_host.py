"""craftwerk's read cap follows the engine rule: the dial when set, else half the active model's n_ctx."""

import yaml


def _models(tmp_path, monkeypatch, n_ctx):
    from craftwerk.ui_qt.shared import read_cap

    d = tmp_path / "models"
    d.mkdir()
    (d / "m.yaml").write_text(
        yaml.safe_dump(
            {
                "model_name": "m",
                "server_parameters": {"host": {"default": "h"}, "port": {"default": 9}, "n_ctx": {"default": n_ctx}},
            }
        )
    )
    monkeypatch.setattr(read_cap, "MODELS_DIR", d)
    read_cap._cache.clear()
    return read_cap


def test_auto_reads_half_the_window(tmp_path, monkeypatch):
    rc = _models(tmp_path, monkeypatch, 96000)
    assert rc.active_model_server({"llm_model": "m"}) == {"host": "h", "port": "9", "context_hard_limit": 96000}
    assert rc.cap_tokens({"llm_model": "m"}) == 48000 and rc.cap_chars({"llm_model": "m"}) == 192000


def test_the_dial_wins_and_legacy_chars_do_not(tmp_path, monkeypatch):
    rc = _models(tmp_path, monkeypatch, 96000)
    assert rc.cap_tokens({"llm_model": "m", "max_read_tokens": 30000}) == 30000
    assert rc.cap_tokens({"llm_model": "m", "max_read_chars": 30000}) == 48000


def test_no_read_site_carries_its_own_rule():
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "craftwerk"
    hits = [p.name for p in src.rglob("*.py") if "max_read_chars" in p.read_text(encoding="utf-8")]
    assert hits == []
