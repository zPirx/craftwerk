"""Incognito points the store at a temp folder, turns shadow commits off, and removes the folder at the end."""

import os
from pathlib import Path


def test_start_and_end(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTKERN_DB_PATH", raising=False)
    from agentkern import git_tools
    from craftwerk.ui_qt.shared import incognito

    monkeypatch.setattr(git_tools, "SHADOW_DISABLED", False)
    monkeypatch.setattr(incognito, "_state", {"dir": None, "saved_shadow": None})
    d = incognito.start(tmp_path)
    try:
        assert incognito.active() and incognito.start(tmp_path) == d
        assert Path(os.environ["AGENTKERN_DB_PATH"]).parent == d and git_tools.SHADOW_DISABLED
        from agentkern.store_db import connect

        connect().close()
        assert (d / "session_store.db").exists()
        assert "AGENTKERN_DB_PATH" not in incognito.child_env()
    finally:
        incognito.end()
        os.environ.pop("AGENTKERN_DB_PATH", None)  # not monkeypatch: it would restore the temp path
    assert not d.exists()


def test_end_refuses_a_folder_it_did_not_make(tmp_path, monkeypatch):
    from craftwerk.ui_qt.shared import incognito

    keep = tmp_path / "craftwerk-incognito-x"
    keep.mkdir()
    monkeypatch.setattr(incognito, "_state", {"dir": keep, "saved_shadow": None})
    incognito.end()
    assert keep.exists()
