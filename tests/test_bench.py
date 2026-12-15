"""The benchmark module: the server command it starts, the per-machine store, the layer search and its refusals."""

import yaml
import pytest

from craftwerk import bench


@pytest.fixture
def home(monkeypatch, tmp_path):
    from craftwerk.ui_qt.shared import model_overrides as mo

    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(mo, "MODELS_DIR", d)
    monkeypatch.setattr(mo, "TMP_DIR", d / "tmp")
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / "bench")
    monkeypatch.setattr(bench, "machine", lambda: {"id": "GPU X 24GB, 64GB RAM"})
    data = {
        "model_name": "p",
        "server_executable_path": "/bin/srv",
        "mmproj_path": "/m/mm.gguf",
        "server_command_template": "{server_executable_path} --model x --mmproj {mmproj_path} --no-mmproj-offload "
        "--n-cpu-moe {n_cpu_moe} --ctx-size {n_ctx} --host {host} --port {port}",
        "server_parameters": {
            "n_ctx": {"default": 1000},
            "port": {"default": 8080},
            "host": {"default": "0.0.0.0"},
            "n_cpu_moe": {"default": 0},
            "vision": {"default": "on"},
        },
    }
    (d / "p.yaml").write_text(yaml.safe_dump(data))
    return d


def test_the_bench_server_leaves_the_context_to_fit(home):
    argv, _, params = bench.build_command("p", {"n_cpu_moe": "6", "vision": "off"})
    assert argv == [
        "/bin/srv",
        "--model",
        "x",
        "--n-cpu-moe",
        "6",
        "--host",
        "127.0.0.1",
        "--port",
        "8091",
        "--fit",
        "on",
    ]
    assert bench.settings_of(params) == {"n_cpu_moe": "6", "vision": "off"}


def test_rows_are_kept_per_machine_and_matched_by_settings(home):
    s = {"n_cpu_moe": "6", "vision": "on"}
    bench.append({"machine": "GPU X 24GB, 64GB RAM", "preset": "p", "settings": s, "n_ctx_fit": 230000})
    bench.append({"machine": "GPU X 24GB, 64GB RAM", "preset": "p", "settings": s, "n_ctx_fit": 235520})
    bench.append({"machine": "Other 8GB, 16GB RAM", "preset": "p", "settings": s, "n_ctx_fit": 9000})
    assert [r["n_ctx_fit"] for r in bench.rows("p")] == [230000, 235520]
    assert bench.fitted_ctx("p", {"n_cpu_moe": 6, "vision": "on"})[0] == 235520
    assert bench.fitted_ctx("p", {"n_cpu_moe": 12, "vision": "on"}) is None


def test_the_target_search_takes_the_fewest_layers(home, monkeypatch):
    calls = []

    def fake(preset, overrides=None, fills=(), image=None, port=bench.PORT, log=print):
        n = int(overrides["n_cpu_moe"])
        calls.append((n, tuple(fills)))
        return {"n_ctx_fit": 100000 + 11000 * min(n, 41), "settings": {"n_cpu_moe": str(n)}}

    monkeypatch.setattr(bench, "measure", fake)
    out = bench.find_layers("p", 230000, log=lambda m: None)
    assert out[-1]["settings"]["n_cpu_moe"] == "12" and calls[-1] == (12, bench.FILLS)
    assert len(calls) <= 9 and all(f == () for _, f in calls[:-1])


def test_a_run_refuses_beside_a_live_server(home, monkeypatch):
    monkeypatch.setattr(bench, "live_servers", lambda: [4242])
    with pytest.raises(RuntimeError, match="llama-server is running"):
        bench.run("p")


def test_a_row_reads_as_one_line():
    line = bench.describe(
        {
            "ts": "2026-12-11T10:00:00",
            "preset": "p",
            "build": "13180",
            "settings": {"n_cpu_moe": "6", "vision": "on"},
            "n_ctx_fit": 235520,
            "fills": [{"tokens": 8000, "pp_tps": 1636.0, "tg_tps": 119.0}],
            "image": "WERK",
        }
    )
    assert "layers in RAM 6" in line and "fits 235520 tokens" in line and "prefill 1636.0 t/s" in line
    assert line.endswith("image read: WERK")


def test_a_row_names_the_settings_that_set_it_apart():
    line = bench.describe(
        {
            "preset": "p",
            "settings": {"n_cpu_moe": "0", "moe_cache_mib": "0", "n_ubatch": "1024", "mmproj_offload": "on"},
            "n_ctx_fit": 102400,
            "fills": [],
        }
    )
    assert "ubatch 1024 | vision encoder on GPU on" in line and "expert cache" not in line


def test_rows_order_by_time_not_by_place_in_the_file(home):
    s = {"n_cpu_moe": "0"}
    bench.append(
        {
            "machine": "GPU X 24GB, 64GB RAM",
            "preset": "p",
            "settings": s,
            "n_ctx_fit": 109056,
            "ts": "2026-12-11T00:43:00+01:00",
        }
    )
    bench.append(
        {
            "machine": "GPU X 24GB, 64GB RAM",
            "preset": "p",
            "settings": s,
            "n_ctx_fit": 121088,
            "ts": "2026-12-10T23:40:00+00:00",
        }
    )
    assert [r["n_ctx_fit"] for r in bench.rows("p")] == [121088, 109056]
    assert bench.fitted_ctx("p", {"n_cpu_moe": 0})[0] == 109056


def test_a_row_shows_its_time_in_local_time():
    from datetime import datetime

    utc = "2026-12-10T23:31:00+00:00"
    local = datetime.fromisoformat(utc).astimezone().strftime("%Y-%m-%d %H:%M")
    assert bench.describe({"ts": utc, "preset": "p", "settings": {}, "n_ctx_fit": 1, "fills": []}).startswith(local)
