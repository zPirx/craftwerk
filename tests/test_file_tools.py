"""Tests for core.file_tools — syntax-check temp-file handling.

Guards the patch-20 leak fix: write_file/apply_patch must not orphan
temp files in the system tmpdir, on success OR on syntax-error paths.
file_tools is pure logic (no Qt), so these need no qapp/qtbot.
"""

import glob
import os
import tempfile

from dev_center.core import file_tools


def _temp_py_files():
    return set(glob.glob(os.path.join(tempfile.gettempdir(), "tmp*.py")))


def test_valid_write_no_leak():
    before = _temp_py_files()
    ok, _ = file_tools.write_file("scratch.py", "x = 1\n", "sess",
                                  dry_run=True)
    assert ok is True
    assert _temp_py_files() == before


def test_invalid_write_rejected_no_leak():
    before = _temp_py_files()
    ok, msg = file_tools.write_file("scratch.py", "def broken(\n", "sess",
                                    dry_run=True)
    assert ok is False
    assert "syntax error" in msg.lower()
    # The leak fix: even on the error path, no temp file survives.
    assert _temp_py_files() == before


def test_non_python_skips_syntax_check():
    """Non-.py files don't go through py_compile at all → no temp file."""
    before = _temp_py_files()
    ok, _ = file_tools.write_file("notes.txt", "anything {[(\n", "sess",
                                  dry_run=True)
    assert ok is True
    assert _temp_py_files() == before
