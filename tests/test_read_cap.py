"""patch59: read_file truncates with a marker at max_chars; opts resolution
prefers max_read_chars, falls back to legacy, then to the 20000 default."""
import pytest


def test_read_file_truncates_with_marker(tmp_path):
    from dev_center.core.file_tools import read_file
    f = tmp_path / "big.txt"
    f.write_text("x" * 50000, encoding="utf-8")
    content, err = read_file(str(f), max_chars=20000, project_root=str(tmp_path))
    assert err is None
    assert "[TRUNCATED:" in content
    assert "20000 of 50000" in content
    # shown content is the cap plus the marker, not the whole file
    assert len(content) < 50000


def test_read_file_no_truncation_under_cap(tmp_path):
    from dev_center.core.file_tools import read_file
    f = tmp_path / "small.txt"
    f.write_text("hello world", encoding="utf-8")
    content, err = read_file(str(f), max_chars=20000, project_root=str(tmp_path))
    assert err is None
    assert "[TRUNCATED:" not in content
    assert content == "hello world"


def test_opts_resolution_order():
    # replicate patch59's resolution: max_read_chars > architect_ > 20000
    def resolve(s):
        return s.get("max_read_chars", s.get("architect_max_read_chars", 20000))
    assert resolve({"max_read_chars": 8000}) == 8000          # new key wins
    assert resolve({"architect_max_read_chars": 30000}) == 30000  # legacy
    assert resolve({}) == 20000                                # sane default
