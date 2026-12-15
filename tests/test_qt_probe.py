"""The Qt probe: only in a --debug launch, loopback only, a fixed set of requests, and its client tool."""

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
pytest.importorskip("PySide6")


def _ask(qapp, req, port):
    import qtprobe

    out = {}
    t = threading.Thread(target=lambda: out.update(r=qtprobe.ask(req, port, timeout=5)))
    t.start()
    end = time.time() + 5
    while t.is_alive() and time.time() < end:
        qapp.processEvents()
        time.sleep(0.005)
    t.join(1)
    return out["r"]


def test_the_probe_opens_only_in_a_debug_launch():
    from craftwerk import qt_probe

    assert qt_probe.probe_port({}) is None
    assert qt_probe.probe_port({"CW_DEBUG_PORT": "9223"}) == 9224
    assert qt_probe.probe_port({"CW_DEBUG_PORT": "9223", "CW_QT_PROBE_PORT": "9300"}) == 9300


def test_the_probe_answers_its_fixed_requests_on_loopback(qapp, tmp_path):
    from PySide6.QtNetwork import QHostAddress
    from PySide6.QtWidgets import QLabel, QScrollArea, QWidget
    from craftwerk import qt_probe

    w = QWidget()
    w.inner = QLabel("probe", w)
    w.area = QScrollArea(w)
    content = QLabel("x" * 50)
    content.setMinimumSize(900, 1600)
    w.area.setWidget(content)
    w.resize(320, 200)
    w.show()
    p = qt_probe.start(w, 0)
    assert p.listening and p.server.serverAddress() == QHostAddress(QHostAddress.SpecialAddress.LocalHost)
    r = _ask(qapp, {"op": "widget", "path": "inner"}, p.port())
    assert r["ok"] and r["result"]["class"] == "QLabel"
    r = _ask(qapp, {"op": "widget", "path": "area"}, p.port())
    assert r["result"]["scroll"]["h_max"] > 0
    r = _ask(qapp, {"op": "shot", "path": "area", "content": True, "out": str(tmp_path)}, p.port())
    assert r["result"]["size"] == [900, 1600] and len(r["result"]["files"]) == 2
    assert all(Path(f).is_file() for f in r["result"]["files"])
    assert _ask(qapp, {"op": "resize", "width": 500}, p.port())["result"]["geometry"][2] == 500
    assert "unknown op" in _ask(qapp, {"op": "eval", "code": "1"}, p.port())["error"]  # no code runs
    assert "not a widget" in _ask(qapp, {"op": "widget", "path": "inner.text"}, p.port())["error"]
    assert "absolute" in _ask(qapp, {"op": "shot", "out": "rel"}, p.port())["error"]
    w.close()
