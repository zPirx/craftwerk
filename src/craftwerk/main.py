import os
import sys
import argparse
from pathlib import Path
from PySide6.QtWidgets import QApplication, QDialog

DEFAULT_DEBUG_PORT = 9223  # where tools/jseval.py and run.sh --debug look


def debug_port(argv, env):
    """The CDP port of a --debug launch: CW_DEBUG_PORT when set, else DEFAULT_DEBUG_PORT; None without --debug."""
    if "--debug" not in argv and "--d" not in argv:
        return None
    return int(env.get("CW_DEBUG_PORT") or DEFAULT_DEBUG_PORT)


sys.argv.extend(["--enable-features=SmoothScrolling", "--enable-smooth-scrolling", "--disable-web-security", "--allow-file-access-from-files", "--log-level=3"])
_port = debug_port(sys.argv, os.environ)
if _port:  # 926: single-browser-process CDP, no renderer race
    os.environ["CW_DEBUG_PORT"] = str(_port)  # the debug badge reads it
    # 932: child-side wait for the port to free (parent teardown race after restart)
    import socket as _s932, time as _t932
    for _i in range(40):
        _sk = _s932.socket(); _sk.setsockopt(_s932.SOL_SOCKET, _s932.SO_REUSEADDR, 1)
        try:
            _sk.bind(("127.0.0.1", _port)); _sk.close(); break
        except OSError:
            _sk.close(); _t932.sleep(0.25)
    sys.argv.append(f"--remote-debugging-port={_port}")
    sys.argv.append("--single-process")  # 930: one proc = one devtools
sys.path.insert(0, str(Path(__file__).parent.parent))

from craftwerk.ui_qt.project_picker import WelcomeWindow
from craftwerk.ui_qt.main_window import CraftwerkWindow
from craftwerk.ui_qt.shared import save_project
from craftwerk.engine_host import wire_agentkern


def _read_current_gpu_state():
    """Returns a dict with keys: power_w (int|None), fan_pct (int|None).
    Both keys present so callers can pull either independently. The old
    2-tuple form is gone — every caller that does state[0]/state[1] keeps
    working through the dict's __getitem__ via the wrapper, but new code
    should use .get('power_w') / .get('fan_pct')."""
    import shutil
    import subprocess
    out = {"power_w": None, "fan_pct": None}
    if not shutil.which("nvidia-smi"):
        return out
    try:
        r = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=power.limit,fan.speed",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            first = r.stdout.strip().split("\n")[0]
            cols = [c.strip() for c in first.split(",")]
            try:
                out["power_w"] = int(round(float(cols[0])))
            except Exception:
                pass
            if len(cols) > 1:
                try:
                    out["fan_pct"] = int(round(float(cols[1])))
                except Exception:
                    pass
    except Exception:
        pass
    return out


def _gpu_log(msg, level="info"):
    """Route GPU-related output to BOTH the in-app System Log and the
    launch terminal. The logging module's QueueHandler (wired in
    logger.py) is what feeds the System Log; bare print() only ever
    reaches the launch terminal.

    During startup (before the GUI is up) the logging side is a no-op
    but print still works. During a button-press apply (GUI is up)
    both work. So every [GPU] line lands wherever the user can see it.
    """
    import logging
    if level == "warning":
        logging.warning(msg)
    elif level == "error":
        logging.error(msg)
    else:
        logging.info(msg)
    # Strip the level prefix from the printed copy if present
    print(msg)


def _apply_gpu_limit(power_watts=None, fix_fans=None, fan_speed_pct=None, force=False):
    """Apply NVIDIA power limit + (optionally) set a fan speed target.

    Runs both commands inside a SINGLE pkexec call so the user types
    the password once. nvidia-settings is invoked as root with the
    user's DISPLAY + XAUTHORITY — root authenticates to X via the
    user's .Xauthority cookie, which is the pattern the old Tkinter
    app used and the one that's known to work on this machine.

    The previous version that used `pkexec ... sudo -u $USER nvidia-settings`
    dropped privileges back to the regular user before running
    nvidia-settings, which re-triggered the X permission check that
    was the original failure mode.
    """
    import shutil
    import subprocess
    import os
    import shlex

    if power_watts is None or fix_fans is None or fan_speed_pct is None:
        try:
            from agentkern.config import AppConfig
            cfg = AppConfig()
            if power_watts is None:
                power_watts = int(cfg.settings.get("gpu_power_limit_w", 350))
            if fix_fans is None:
                fix_fans = bool(cfg.settings.get("gpu_fix_fans", True))
            if fan_speed_pct is None:
                fan_speed_pct = int(cfg.settings.get("gpu_fan_speed_pct", 33))
        except Exception:
            if power_watts is None: power_watts = 350
            if fix_fans is None:    fix_fans = True
            if fan_speed_pct is None: fan_speed_pct = 33

    fan_speed_pct = max(0, min(100, int(fan_speed_pct)))

    if not shutil.which("nvidia-smi"):
        _gpu_log("[GPU] nvidia-smi not found — skipping", "warning")
        return False, "nvidia-smi not found"

    cur = _read_current_gpu_state()
    cur_power = cur.get("power_w") if isinstance(cur, dict) else None

    need_power = force or cur_power is None or cur_power != int(power_watts)
    need_fan   = fix_fans

    if not need_power and not need_fan:
        _gpu_log(f"[GPU] nothing to do (power already {cur_power}W, "
                 "fans not requested)")
        return True, f"already at {cur_power}W"

    sudo = "pkexec" if shutil.which("pkexec") else "sudo"
    display    = os.environ.get("DISPLAY", "")
    xauthority = os.environ.get("XAUTHORITY", "")

    if need_fan and not display:
        _gpu_log("[GPU] no DISPLAY env — skipping fan (headless?)", "warning")
        need_fan = False
        if not need_power:
            return False, "no DISPLAY for fan, no power change needed"

    parts = []
    if need_power:
        parts.append(f"nvidia-smi -pl {int(power_watts)}")
    if need_fan:
        # Pass DISPLAY + XAUTHORITY to nvidia-settings so it can find
        # the X server and authenticate via the user's .Xauthority
        # cookie even though the process is running as root.
        parts.append(
            f"env DISPLAY={shlex.quote(display)} "
            f"XAUTHORITY={shlex.quote(xauthority)} "
            f"/usr/bin/nvidia-settings "
            f"-a '*:1[gpu:0]/GPUFanControlState=1' "
            f"-a '*:1[fan-0]/GPUTargetFanSpeed={fan_speed_pct}' "
            f"-a '*:1[fan-1]/GPUTargetFanSpeed={fan_speed_pct}'"
        )

    combined = " && ".join(parts)
    cmd = [sudo, "sh", "-c", combined]

    _gpu_log(f"[GPU] running: {combined}")

    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception as e:
        _gpu_log(f"[GPU] ✗ pkexec invocation crashed: {e}", "error")
        return False, f"pkexec crashed: {e}"

    stdout = r.stdout or ""
    stderr = r.stderr or ""
    combined_out = stdout + ("\n" + stderr if stderr else "")

    ns_errors = [ln for ln in combined_out.splitlines()
                  if ln.strip().startswith("ERROR:")]

    if r.returncode != 0:
        _gpu_log(f"[GPU] ✗ pkexec returned {r.returncode}: "
                 f"{combined_out.strip()[:300]}", "warning")
        return False, f"pkexec rc={r.returncode}"

    if ns_errors:
        _gpu_log(f"[GPU] ✗ nvidia-settings rejected: "
                 f"{' | '.join(ln.strip()[7:120] for ln in ns_errors[:3])}",
                 "warning")
        return False, "nvidia-settings permission denied"

    # Read back to confirm
    import time
    time.sleep(0.3)
    after = _read_current_gpu_state()
    actual_power = after.get("power_w") if isinstance(after, dict) else None
    actual_fan   = after.get("fan_pct") if isinstance(after, dict) else None

    results = []
    overall_ok = True

    if need_power:
        if actual_power == int(power_watts):
            results.append(f"✓ power={actual_power}W")
            _gpu_log(f"[GPU] ✓ power limit confirmed at {actual_power}W")
        else:
            results.append(f"✗ power={actual_power}W (target {power_watts}W)")
            _gpu_log(f"[GPU] ✗ power readback {actual_power}W "
                     f"!= target {power_watts}W", "warning")
            overall_ok = False
    elif actual_power is not None:
        results.append(f"power={actual_power}W")

    if need_fan:
        if actual_fan is None:
            results.append(f"~ fan target {fan_speed_pct}% (readback failed)")
            _gpu_log("[GPU] ~ fan set but couldn't read back", "warning")
        elif abs(actual_fan - fan_speed_pct) <= 3:
            results.append(f"✓ fan={actual_fan}%")
            _gpu_log(f"[GPU] ✓ fan speed confirmed at {actual_fan}% "
                     f"(target {fan_speed_pct}%)")
        else:
            results.append(f"✗ fan={actual_fan}% (target {fan_speed_pct}%)")
            _gpu_log(f"[GPU] ✗ fan readback {actual_fan}% "
                     f"!= target {fan_speed_pct}%", "warning")
            overall_ok = False
    elif actual_fan is not None:
        results.append(f"fan={actual_fan}%")

    return overall_ok, " · ".join(results) if results else "applied"





def _gpu_apply_on_startup_enabled() -> bool:
    """Read the global GPU-apply-on-startup flag from settings.json without
    needing a project context. The setting lives in the GLOBAL config so
    it applies regardless of which project the user opens."""
    try:
        import json as _json
        from pathlib import Path as _P
        for candidate in (
            _P.home() / ".config" / "craftwerk" / "settings.json",
        ):
            if candidate.exists():
                data = _json.loads(candidate.read_text(encoding="utf-8"))
                return bool(data.get("gpu_apply_on_startup", False))
    except Exception:
        pass
    return False



# 1121: single-instance guard - one app per project. Two instances share the
# sqlite store, the git tree, and the CDP port; a restore from either
# stash-clobbers the other's uncommitted work (2026-07-12 session).
def _acquire_instance_lock(project_root):
    import os
    lock = Path(project_root) / ".craftwerk" / "app.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.exists():
        try:
            pid = int(lock.read_text().strip())
            if pid == os.getpid():
                raise ProcessLookupError  # 1121b: own PID (execv restart keeps PID, skips atexit) - take over
            os.kill(pid, 0)  # raises if dead
            print(f"[GUARD] craftwerk already running for this project "
                  f"(PID {pid}) - refusing second instance.")
            return None
        except (ValueError, ProcessLookupError, PermissionError):
            pass  # stale/garbled lock - take over
    lock.write_text(str(os.getpid()))
    import atexit
    atexit.register(lambda: lock.unlink(missing_ok=True))
    return lock


def main():
    wire_agentkern()  # before any AppConfig, so the engine reads craftwerk's folders
    parser = argparse.ArgumentParser()
    parser.add_argument("-gpulimit", action="store_true",
                        help="Apply nvidia-smi power limit + fan curve at startup")
    # patch132: bypass the picker and open a project directly.
    parser.add_argument("--craftwerk", dest="craftwerk",
                        action="store_true",
                        help="Open the craftwerk repo itself "
                             "(skip the project picker).")
    parser.add_argument("--incognito", action="store_true",
                        help="Keep this session's chat store in a temp folder deleted at exit (no shadow commits).")
    parser.add_argument("--project", dest="project_path",
                        default=None,
                        help="Open this project path directly "
                             "(skip the project picker).")
    args, _ = parser.parse_known_args()

    # Apply GPU limits if requested via CLI flag OR via the saved setting.
    if args.gpulimit or _gpu_apply_on_startup_enabled():
        _apply_gpu_limit()  # reads saved power/fan settings from AppConfig

    app = QApplication(sys.argv)
    # patch624: global tooltip wake-up delay from settings
    try:
        from PySide6.QtWidgets import QProxyStyle, QStyle
        from agentkern.config import AppConfig as _AC624
        import json as _json627
        _tt_file = _AC624().global_cfg.config_file  # patch627: global cfg on disk
        class _TooltipStyle(QProxyStyle):
            def styleHint(self, hint, option=None, widget=None, returnData=None):
                if hint == QStyle.StyleHint.SH_ToolTip_WakeUpDelay:
                    try:
                        return int(_json627.loads(_tt_file.read_text(encoding='utf-8')).get('tooltip_delay_ms', 700))
                    except Exception:
                        return 700
                return super().styleHint(hint, option, widget, returnData)
        app.setStyle(_TooltipStyle(app.style()))
    except Exception as _e624:
        import logging; logging.warning('tooltip delay style failed: %s', _e624)

    selected_path = None

    # patch132: --craftwerk -> repo root (this file is
    # src/craftwerk/main.py; repo root is three parents up). --project
    # opens an explicit path. Either skips the picker, like -rldeck.
    if not selected_path and getattr(args, 'craftwerk', False):
        _repo_root = Path(__file__).resolve().parents[2]
        if _repo_root.exists():
            selected_path = _repo_root
            save_project("Craftwerk", str(selected_path))
    # patch604: --p-<flag> resolves a project by its 'flag' field in projects.json.
    if not selected_path:
        _pf = [a[4:] for a in sys.argv if a.startswith("--p-")]
        if _pf:
            from craftwerk.ui_qt.shared import load_projects
            _hit = next((e for e in load_projects() if e.get("flag") == _pf[0]), None)
            if _hit and Path(_hit["path"]).exists():
                selected_path = Path(_hit["path"])
                save_project(_hit["name"], str(selected_path))
            else:
                import logging
                logging.error("[CLI] --p-%s: no project with that flag", _pf[0])
    if not selected_path and getattr(args, 'project_path', None):
        _p = Path(args.project_path).expanduser().resolve()
        if _p.exists():
            selected_path = _p
            save_project(_p.name, str(selected_path))
        else:
            import logging
            logging.error("[CLI] --project path not found: %s", _p)
    if not selected_path:
        picker = WelcomeWindow()
        if picker.exec() == QDialog.DialogCode.Accepted and picker.selected_path:
            selected_path = picker.selected_path

    if selected_path:
        _lock1121 = _acquire_instance_lock(selected_path)
        if _lock1121 is None:
            sys.exit(1)
        if getattr(args, "incognito", False) or getattr(locals().get("picker"), "incognito", False):
            from craftwerk.ui_qt.shared import incognito
            incognito.start(selected_path)  # r-095: before the window, so no turn reaches the project store
        initial_prompt = getattr(picker, "initial_prompt", "") if "picker" in dir() else ""  # [onboard-main-v1]
        initial_agent_mode = getattr(picker, "initial_agent_mode", "") if "picker" in dir() else ""  # [onboard-main-v1]
        initial_enable_thinking = getattr(picker, "initial_enable_thinking", None) if "picker" in dir() else None  # [onboard-main-v1]
        window = CraftwerkWindow(selected_path, initial_prompt=initial_prompt,
                                  initial_agent_mode=initial_agent_mode,
                                  initial_enable_thinking=initial_enable_thinking)
        if "picker" in dir():
            picker.deleteLater()  # patch667: a live accepted dialog holds WM activation
        window.show()
        from craftwerk import qt_probe
        window._qt_probe = qt_probe.start(window)  # --debug only: tools/qtprobe.py reads the live widgets
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: (window.raise_(), window.activateWindow()))  # patch667: WM grants only post-loop
        app.exec()
        import logging
        logging.shutdown()
        import os
        try:
            _lock1121.unlink(missing_ok=True)  # 1121: atexit skipped by _exit
        except Exception:
            pass
        os._exit(0)

if __name__ == "__main__":
    main()
