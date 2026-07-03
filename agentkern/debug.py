"""Named debug channels for Dev-Center.

ONE log call, N consumers. A channel is a string key (e.g. "skill",
"compaction", "controller"). Each is independently on/off via the global
config key `debug_channels` (a dict). When off, log() is a cheap no-op.

When on, a line goes to TWO sinks:
  - the System Log (tagged "[<channel>] ..."), live in the UI
  - a per-session file .craftwerk/logs/debug/session_<ts>.log

Layering: this lives in `core` but the System-Log sink lives in `ui_qt`.
global_logs is imported LAZILY inside the log call so importing this module
headless (tests, CLI) never drags in Qt. Every sink write is wrapped so a
logging failure can NEVER raise into the code being instrumented.
"""
from __future__ import annotations
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

# Channels known to the system. Registering is idempotent; the Settings panel
# renders one checkbox per registered channel. Registration does NOT enable —
# enablement is the config dict.
_REGISTERED: dict[str, str] = {}

# Resolved once per process: the open session file handle + its path.
_session_file = None
_session_path: Optional[Path] = None
_project_root: Optional[Path] = None

# On/off state lives HERE, not in AppConfig — core has no ambient config
# access (config is constructed by the UI and threaded down). The Settings
# panel and a controller-startup seed both write this set directly.
_ENABLED: set[str] = set()

_KEEP_SESSIONS = 10  # prune oldest debug session files beyond this many


def register_channel(name: str, description: str = "") -> None:
    """Make a channel known (for the Settings UI). Idempotent."""
    if name and name not in _REGISTERED:
        _REGISTERED[name] = description or name


def registered_channels() -> dict[str, str]:
    return dict(_REGISTERED)


def set_project_root(root) -> None:
    """Tell the debug system where to write its session file. Called once at
    controller/session bootstrap. Changing it closes the current file so the
    next log() reopens under the new root."""
    global _project_root, _session_file, _session_path
    new = Path(root) if root else None
    if new != _project_root:
        _close_session_file()
        _project_root = new


def _config_enabled(channel: str) -> bool:
    """On/off from the local _ENABLED set. NEVER raises -> OFF on any error."""
    try:
        return channel in _ENABLED
    except Exception:
        return False


def set_enabled(channel: str, on: bool) -> None:
    """Turn one channel on/off (called by the Settings checkbox handler)."""
    try:
        if on:
            _ENABLED.add(channel)
        else:
            _ENABLED.discard(channel)
    except Exception:
        pass


def set_all_enabled(mapping) -> None:
    """Seed the whole enabled-set from a {channel: bool} dict (controller
    startup reads app_config['debug_channels'] and calls this once)."""
    try:
        _ENABLED.clear()
        for ch, on in (mapping or {}).items():
            if on:
                _ENABLED.add(ch)
    except Exception:
        pass


def enabled_snapshot() -> dict:
    """Current {channel: bool} over all REGISTERED channels — for persisting
    back to app_config['debug_channels'] on change."""
    try:
        return {ch: (ch in _ENABLED) for ch in _REGISTERED}
    except Exception:
        return {}


def _debug_dir() -> Optional[Path]:
    root = _project_root
    if root is None:
        return None
    try:
        from agentkern.config import dc_dir as _dc665
        d = _dc665(root) / "logs" / "debug"
        d.mkdir(parents=True, exist_ok=True)
        return d
    except Exception:
        return None


def _prune_old(d: Path) -> None:
    try:
        files = sorted(d.glob("session_*.log"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[_KEEP_SESSIONS:]:
            try:
                old.unlink()
            except Exception:
                pass
    except Exception:
        pass


def _open_session_file():
    global _session_file, _session_path
    if _session_file is not None:
        return _session_file
    d = _debug_dir()
    if d is None:
        return None
    try:
        _prune_old(d)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        _session_path = d / ("session_" + ts + ".log")
        # line-buffered append; never holds an exclusive lock
        _session_file = open(_session_path, "a", buffering=1, encoding="utf-8")
        return _session_file
    except Exception:
        _session_file = None
        _session_path = None
        return None


def _close_session_file():
    global _session_file, _session_path
    try:
        if _session_file is not None:
            _session_file.close()
    except Exception:
        pass
    _session_file = None
    _session_path = None


def log(channel: str, msg: str) -> None:
    """Log to a channel. Cheap no-op when the channel is off. NEVER raises."""
    try:
        if not _config_enabled(channel):
            return
    except Exception:
        return
    line = "[" + str(channel) + "] " + str(msg)
    # Sink 1: System Log (live UI). Lazy import keeps core headless-safe.
    try:
        from craftwerk.ui_qt.shared.logs import global_logs
        global_logs.append("System Log", line)
    except Exception:
        pass
    # Sink 2: per-session file.
    try:
        f = _open_session_file()
        if f is not None:
            stamp = time.strftime("%H:%M:%S")
            f.write(stamp + " " + line + "\n")
    except Exception:
        pass


def is_enabled(channel: str) -> bool:
    """Public guard for callers that want to skip building an expensive
    message string before calling log()."""
    return _config_enabled(channel)


def session_path() -> Optional[Path]:
    return _session_path


# Core channels, registered at import so the Settings panel can render their
# checkboxes regardless of when the controller seeds enabled-state. Adding a
# channel = one register_channel line here + log() calls at the call sites.
register_channel("skill", "Skill lifecycle: use_skill/end_skill, span open/close")
register_channel("compaction", "Compaction trigger/fold/rollup")
register_channel("render", "Chat replay + JS call emission")
register_channel("monaco", "Diff/editor Monaco diagnostics")
register_channel("selection", "Explorer selection / tri-state tracing (SEL-TRACE)")
register_channel("fs_commit", "git commit-on-edit (shadow branch)")
register_channel("bridge", "QWebChannel attach/drain")
register_channel("watchdog", "GUI-thread stall detector (>150ms blocks)")
register_channel("cleanup", "Destructive cleanup: drop/delete/VACUUM + eligibility verdicts (§0.1)")
