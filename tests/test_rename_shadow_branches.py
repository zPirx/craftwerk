"""The shadow branch planner names each old branch once, refuses a taken target, and --apply keeps the commits."""
import importlib.util
import subprocess
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "rsb", Path(__file__).resolve().parents[1] / "tools" / "migrate" / "rename_shadow_branches.py")
rsb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rsb)


def _repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    def g(*a):
        return subprocess.run(["git", "-C", str(r), *a], capture_output=True, text=True, check=True).stdout.strip()
    g("init", "-q", "-b", "main")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
    for b in ("craftwerk/session-a", "dev-center/session-b", "craftwerk/session-c", "agentkern/session-c"):
        g("branch", b)
    return r, g


def test_plan_and_apply(tmp_path, capsys):
    r, g = _repo(tmp_path)
    plan = {old: (new, status) for old, new, _sha, status in rsb.plan_renames(r)}
    assert plan == {"craftwerk/session-a": ("agentkern/session-a", "rename"),
                    "craftwerk/session-c": ("agentkern/session-c", "target exists"),
                    "dev-center/session-b": ("agentkern/session-b", "rename")}
    sha = g("rev-parse", "craftwerk/session-a")
    assert rsb.main([str(r)]) == 0 and "dry run" in capsys.readouterr().out
    assert g("branch", "--list", "agentkern/session-a") == ""
    assert rsb.main(["--apply", str(r)]) == 0
    out = capsys.readouterr().out
    assert out.count("renamed") == 2 and "MISMATCH" not in out
    assert g("rev-parse", "agentkern/session-a") == sha
    assert g("branch", "--list", "craftwerk/session-c") != ""


def test_a_relative_path_is_refused(capsys):
    assert rsb.main(["relative/repo"]) == 2
    assert "REFUSED" in capsys.readouterr().out
