"""One benchmark at a time: stop the live llama-server, run python -m craftwerk.bench, restart the server.

A request is a dict: preset, mode (measure, target, ladder), target, settings (key -> value over the preset's
Settings values), apply (save the chosen row's settings and safe context as the preset's override), source (user or
agent), chat_session_id, restart_model. The agent's tool queues a request from its worker thread; the controller
starts it once the turn ends, since a run stops the server that turn talks to.
"""

import json
import os
import sys
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from craftwerk import bench

SRC_ROOT = str(Path(bench.__file__).resolve().parent.parent)


def chosen_row(req, rows):
    """The row a request applies: the full measure of a measure or a target run; a ladder applies none."""
    if req.get("mode") == "ladder":
        return None
    full = [r for r in rows if r.get("fills") and not r.get("error") and r.get("n_ctx_fit")]
    return full[-1] if full else None


class BenchRunner(QObject):
    line = Signal(str)
    started = Signal(dict)
    finished = Signal(dict)  # {"request", "rows", "error", "applied", "server_ready"}

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._pending = []
        self._proc = None
        self._req = None
        self._buf = ""
        self._result = None
        self._poll = None
        self.context_provider = None  # set by the controller: () -> {"preset", "settings"} of the live chat

    def queue(self, req):
        """Hold a request until start; safe from any thread."""
        with self._lock:
            self._pending.append(dict(req))

    def take_pending(self):
        with self._lock:
            return self._pending.pop(0) if self._pending else None

    def pending(self):
        with self._lock:
            return [dict(r) for r in self._pending]

    def busy(self):
        return self._req is not None

    def start(self, req):
        """Stop the live server, start the run; False when one runs already."""
        if self.busy():
            return False
        from craftwerk.ui_qt.shared import llm_manager

        self._req = dict(req)
        self._req["was_live"] = bool(bench.live_servers())
        if self._req["was_live"]:
            llm_manager.stop_server()
        args = [
            "-m",
            "craftwerk.bench",
            "run",
            "--preset",
            req["preset"],
            "--mode",
            req.get("mode") or "measure",
            "--json",
        ]
        if req.get("target"):
            args += ["--target", str(int(req["target"]))]
        for k, v in (req.get("settings") or {}).items():
            args += ["--set", f"{k}={v}"]
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONPATH", os.pathsep.join(p for p in (SRC_ROOT, env.value("PYTHONPATH")) if p))
        self._proc = QProcess(self)
        self._proc.setProcessEnvironment(env)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._read)
        self._proc.finished.connect(self._done)
        self._buf, self._result = "", None
        self._proc.start(sys.executable, args)
        self.started.emit(dict(self._req))
        return True

    def cancel(self):
        """End the run; the benchmark stops its own server on SIGTERM, and the live one starts again."""
        if self._proc is not None:
            self._proc.terminate()

    def _read(self):
        self._buf += self._proc.readAllStandardOutput().data().decode("utf-8", errors="replace")
        while "\n" in self._buf:
            ln, self._buf = self._buf.split("\n", 1)
            if ln.startswith('{"error"'):
                try:
                    self._result = json.loads(ln)
                except ValueError:
                    pass
            elif ln.strip():
                self.line.emit(ln.strip())

    def _done(self, code, _status):
        self._read()
        req, res = self._req, self._result or {"error": f"the benchmark exited {code} with no result", "rows": []}
        out = {
            "request": req,
            "rows": res.get("rows") or [],
            "error": res.get("error"),
            "applied": None,
            "server_ready": None,
        }
        if req.get("apply") and not out["error"]:
            row = chosen_row(req, out["rows"])
            if row is not None:
                out["applied"] = bench.apply_row(req["preset"], row)
                self.line.emit(
                    f"applied to {req['preset']}: n_ctx {out['applied']['n_ctx']}, "
                    f"layers in RAM {out['applied'].get('n_cpu_moe', '-')}"
                )
        self._proc = None
        if req.get("was_live") and req.get("restart_model"):
            self._restart(out)
        else:
            self._finish(out)

    def _restart(self, out):
        from craftwerk.ui_qt.shared import llm_manager, read_cap

        model = out["request"]["restart_model"]
        port = read_cap.active_model_server({"llm_model": model}).get("port", "8080")
        self.line.emit(f"starting {model} again")
        llm_manager.start_server(model)
        tries = {"n": 0}

        def _tick():
            tries["n"] += 1
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=0.5) as r:
                    ok = json.loads(r.read()).get("status") == "ok"
            except Exception:
                ok = False
            if ok or tries["n"] >= 450:
                self._poll.stop()
                out["server_ready"] = ok
                self._finish(out)

        self._poll = QTimer(self)
        self._poll.timeout.connect(_tick)
        self._poll.start(2000)

    def _finish(self, out):
        self._req = None
        self.finished.emit(out)


_runner = None


def runner():
    """The one runner of this app, built on first use after the QApplication exists."""
    global _runner
    if _runner is None:
        _runner = BenchRunner()
    return _runner


def summary(out):
    """The result of one run as the chat and the agent read it."""
    req = out.get("request") or {}
    head = f"Benchmark of {req.get('preset')} ({req.get('mode') or 'measure'})"
    if out.get("error"):
        lines = [head + ": " + out["error"]]
    else:
        lines = [head + ":"] + ["- " + bench.describe(r) for r in out.get("rows") or []]
    a = out.get("applied")
    if a:
        lines.append(
            f"Applied to the preset: n_ctx {a.get('n_ctx')}, layers in RAM {a.get('n_cpu_moe', '-')}, "
            f"vision {a.get('vision', '-')}."
        )
    if out.get("server_ready") is False:
        lines.append("The LLM server did not answer within 15 minutes of its restart; check the server log.")
    return "\n".join(lines)
