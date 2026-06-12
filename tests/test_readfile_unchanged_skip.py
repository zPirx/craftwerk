"""patch520: disk_delta core + ReadFileTool stub branch (headless)."""
from dev_center.core import store_files as sf

def test_disk_delta_missing(tmp_path):
    # no in-context copy -> 'missing' (never blocks a first read)
    p = tmp_path / "a.txt"; p.write_text("hello")
    assert sf.disk_delta("a.txt", "no_such_session", 80000, tmp_path) == "missing"

def test_force_field_present():
    from dev_center.core.tool_registry import ReadFileArgs
    a = ReadFileArgs(path="x.txt")
    assert a.force is False
    assert ReadFileArgs(path="x.txt", force=True).force is True
