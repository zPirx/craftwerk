"""Incognito: open a project with its chat store in a temporary folder that is removed when craftwerk exits.

Stage 1 of G3. What it covers: the engine store (chat turns, summaries, findings, the prompt ledger) lives in a
fresh temp folder through AGENTKERN_DB_PATH, and shadow commits are off. What it does not cover is listed in
CAVEATS and shown to the user before the open; encryption at rest (SQLCipher) is stage 2."""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

CAVEATS = ("Incognito keeps this session's chat store in a temporary folder that is deleted when Craftwerk exits, "
           "and makes no shadow commits. It does not undo files the agent writes in the project, logs and settings "
           "Craftwerk keeps in .craftwerk and .agentkern, or what the model server receives. A crash or a killed "
           "process can leave the temporary folder behind until the system clears its temp space.")

_state = {"dir": None, "saved_shadow": None}


def active():
    """True while an incognito store is in use in this process."""
    return _state["dir"] is not None


def store_dir():
    """The temporary folder holding the store, or None."""
    return _state["dir"]


def start(project_path=None):
    """Point the engine store at a fresh temp folder, turn shadow commits off, and remove the folder at exit.
    Call before the window opens; a second call returns the folder already in use."""
    if _state["dir"] is not None:
        return _state["dir"]
    from agentkern import git_tools
    from agentkern.store_db import DB_FILENAME
    d = Path(tempfile.mkdtemp(prefix="craftwerk-incognito-")).resolve()
    _state["dir"], _state["saved_shadow"] = d, git_tools.SHADOW_DISABLED
    os.environ["AGENTKERN_DB_PATH"] = str(d / DB_FILENAME)
    git_tools.SHADOW_DISABLED = True
    atexit.register(end)
    return d


def end():
    """Remove the temp store. The env pointer stays set, so a late write in this process can never reach the
    project's persistent store; a child process is started without it (child_env)."""
    d = _state["dir"]
    if d is None:
        return
    if d.name.startswith("craftwerk-incognito-") and d.parent == Path(tempfile.gettempdir()).resolve():
        shutil.rmtree(d, ignore_errors=True)


def child_env():
    """os.environ for a child process: without the incognito store pointer, so a re-opened project is persistent."""
    env = dict(os.environ)
    if active():
        env.pop("AGENTKERN_DB_PATH", None)
    return env
