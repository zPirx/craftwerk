"""The agent's benchmark tools, the runner's queue and result, and the safe context a measured row applies."""

import yaml
import pytest

from craftwerk import bench, bench_tools
from craftwerk.ui_qt.shared import bench_runner


@pytest.fixture
def home(monkeypatch, tmp_path, qapp):
    from craftwerk.ui_qt.shared import model_overrides as mo

    d = tmp_path / "models"
    d.mkdir()
    monkeypatch.setattr(mo, "MODELS_DIR", d)
    monkeypatch.setattr(mo, "TMP_DIR", d / "tmp")
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / "bench")
    monkeypatch.setattr(bench, "machine", lambda: {"id": "GPU X 24GB, 64GB RAM", "cpu": "cpu"})
    data = {
        "model_name": "p",
        "server_command_template": "srv --n-cpu-moe {n_cpu_moe} --ctx-size {n_ctx}",
        "server_parameters": {"n_ctx": {"default": 100000}, "n_cpu_moe": {"default": 0}, "vision": {"default": "on"}},
    }
    (d / "p.yaml").write_text(yaml.safe_dump(data))
    r = bench_runner.BenchRunner()
    r.context_provider = lambda: {"preset": "p", "settings": {"n_cpu_moe": "0"}}
    monkeypatch.setattr(bench_runner, "_runner", r)
    return r


ROW = {
    "machine": "GPU X 24GB, 64GB RAM",
    "preset": "p",
    "settings": {"n_cpu_moe": "6", "vision": "on"},
    "n_ctx_fit": 236288,
    "fills": [{"tokens": 8000, "pp_tps": 1546.7, "tg_tps": 91.8}],
    "build": "13180",
}


def test_the_read_tool_names_the_machine_the_preset_and_the_rows(home):
    bench.append(ROW)
    out = bench_tools.ReadLlmBenchmarksTool().execute(bench_tools.ReadLlmBenchmarksArgs()).content
    assert "machine: GPU X 24GB, 64GB RAM" in out and "active preset: p" in out
    assert "| 236288 |" in out and "presets: p" in out and "| experts in RAM |" in out


def test_the_queue_tool_refuses_what_cannot_run_and_queues_the_rest(home):
    t, A = bench_tools.QueueLlmBenchmarkTool(), bench_tools.QueueLlmBenchmarkArgs
    assert t.execute(A(preset="nope")).is_error
    assert t.execute(A(settings={"temp": "1"})).is_error
    assert t.execute(A(mode="target")).is_error
    assert t.execute(A(mode="ladder", apply=True)).is_error
    r = t.execute(A(mode="target", target_ctx=300000, apply=True), {"chat_session_id": "c1"})
    assert not r.is_error and "[benchmark result]" in r.content
    assert home.pending() == [
        {
            "preset": "p",
            "mode": "target",
            "target": 300000,
            "settings": {},
            "apply": True,
            "source": "agent",
            "chat_session_id": "c1",
        }
    ]
    assert "about 8 minutes" in t.confirmation_message({"mode": "target", "apply": True})


def test_a_measured_row_applies_a_safe_context(home):
    from craftwerk.ui_qt.shared import model_overrides as mo

    assert bench.safe_ctx(236288) == 229376 and bench.safe_ctx(703744) == 696320
    bench.apply_row("p", ROW)
    assert mo.merged_params("p")["n_ctx"] == 229376 and str(mo.merged_params("p")["n_cpu_moe"]) == "6"


def test_the_summary_carries_rows_applied_values_and_a_dead_restart():
    out = {
        "request": {"preset": "p", "mode": "target"},
        "rows": [ROW],
        "error": None,
        "applied": {"n_ctx": 229376, "n_cpu_moe": "6", "vision": "on"},
        "server_ready": False,
    }
    text = bench_runner.summary(out)
    assert text.startswith("Benchmark of p (target):") and "fits 236288 tokens" in text
    assert "Applied to the preset: n_ctx 229376" in text and "did not answer" in text
    assert bench_runner.chosen_row({"mode": "ladder"}, [ROW]) is None
    assert bench_runner.chosen_row({"mode": "target"}, [{"n_ctx_fit": 9, "fills": []}, ROW]) is ROW


def test_craftwerk_skills_are_in_the_agent_skills_form():
    from pathlib import Path
    from agentkern import skills

    found = sorted((Path(bench.__file__).parent / "skills").glob("*/SKILL.md"))
    assert "measure-llm-server" in [f.parent.name for f in found]
    for f in found:
        s = skills._load_skill_file(f, "host", f.parent)
        assert s is not None and s.warnings == [] and "write_authority" in s.raw_frontmatter["metadata"], f
