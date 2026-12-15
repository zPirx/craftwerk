"""The Qt twin of the CDP port: under --debug the running window answers tools/qtprobe.py on 127.0.0.1, so a layout
is checked in the real app with its real theme, fonts and window size, where an offscreen render skips the window's
size-hint propagation.

Requests are one JSON line each, from a fixed set: window, widget, tree, shot and resize. The probe runs no code it
is sent, and listens on the loopback address alone.
"""

import json
import os
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtWidgets import QAbstractScrollArea, QScrollArea, QWidget

DEFAULT_PORT = 9224  # beside CDP's 9223
SLICE = 1400  # a shot taller than this is saved as several PNG slices


def probe_port(env=None):
    """The probe's port in a --debug launch (CW_DEBUG_PORT set): CW_QT_PROBE_PORT, else DEFAULT_PORT; else None."""
    env = os.environ if env is None else env
    if not env.get("CW_DEBUG_PORT"):
        return None
    return int(env.get("CW_QT_PROBE_PORT") or DEFAULT_PORT)


def resolve(window, path):
    """The widget at a dotted attribute path from the window, e.g. settings_panel.bench_section.table."""
    obj = window
    for part in [p for p in (path or "").split(".") if p]:
        obj = getattr(obj, part)
    if not isinstance(obj, QWidget):
        raise ValueError(f"{path!r} is a {type(obj).__name__}, not a widget")
    return obj


def describe(w):
    g = w.geometry()
    out = {
        "class": type(w).__name__,
        "object_name": w.objectName(),
        "visible": w.isVisible(),
        "geometry": [g.x(), g.y(), g.width(), g.height()],
        "size_hint": [w.sizeHint().width(), w.sizeHint().height()],
        "min_size_hint": [w.minimumSizeHint().width(), w.minimumSizeHint().height()],
        "min": [w.minimumWidth(), w.minimumHeight()],
        "max": [w.maximumWidth(), w.maximumHeight()],
    }
    if isinstance(w, QAbstractScrollArea):
        out["scroll"] = {
            "h_max": w.horizontalScrollBar().maximum(),
            "v_max": w.verticalScrollBar().maximum(),
            "viewport": [w.viewport().width(), w.viewport().height()],
        }
    return out


def _tree(w, depth):
    out = describe(w)
    if depth > 0:
        kids = [c for c in w.children() if isinstance(c, QWidget)]
        out["children"] = [_tree(c, depth - 1) for c in kids]
    return out


def _shot(window, req):
    w = resolve(window, req.get("path"))
    if req.get("content"):  # a scroll area's whole content, not the part in view
        area = w if isinstance(w, QScrollArea) else w.findChild(QScrollArea)
        if area is not None and area.widget() is not None:
            w = area.widget()
    folder = Path(req.get("out") or "")
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("out must be an existing absolute folder")
    stem = (req.get("path") or "window").replace(".", "-")
    img = w.grab().toImage()
    files = []
    for n, y in enumerate(range(0, img.height(), SLICE)):
        f = folder / f"{stem}-{n}.png"
        img.copy(0, y, img.width(), min(SLICE, img.height() - y)).save(str(f))
        files.append(str(f))
    return {"files": files, "size": [img.width(), img.height()]}


def _resize(window, req):
    window.resize(int(req["width"]), int(req.get("height") or window.height()))
    return describe(window)


OPS = {
    "window": lambda window, req: describe(window),
    "widget": lambda window, req: describe(resolve(window, req.get("path"))),
    "tree": lambda window, req: _tree(resolve(window, req.get("path")), int(req.get("depth", 1))),
    "shot": _shot,
    "resize": _resize,
}


def handle(window, line):
    """One request line -> one reply dict; an error is a reply, never a raise."""
    try:
        req = json.loads(line)
        op = req.get("op")
        if op not in OPS:
            return {"error": f"unknown op {op!r}; the probe answers " + ", ".join(OPS)}
        return {"ok": True, "result": OPS[op](window, req)}
    except Exception as e:  # noqa: BLE001 - a bad request is answered, the app keeps running
        return {"error": repr(e)[:300]}


class Probe(QObject):
    def __init__(self, window, port):
        super().__init__(window)
        self.window = window
        self.server = QTcpServer(self)
        self.server.newConnection.connect(self._accept)
        self.listening = self.server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), port)

    def port(self):
        return self.server.serverPort()

    def _accept(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            buf = bytearray()

            def read(sock=sock, buf=buf):
                buf.extend(bytes(sock.readAll()))
                if b"\n" not in buf or sock.property("answered"):
                    return
                sock.setProperty("answered", True)
                sock.write((json.dumps(handle(self.window, bytes(buf).split(b"\n", 1)[0])) + "\n").encode())
                sock.disconnectFromHost()

            sock.readyRead.connect(read)
            sock.disconnected.connect(sock.deleteLater)


def start(window, port=None):
    """Open the probe on the window when this is a --debug launch -> the Probe, or None."""
    port = probe_port() if port is None else port
    if port is None:
        return None
    probe = Probe(window, port)
    print(
        f">> Qt probe on 127.0.0.1:{probe.port()} (tools/qtprobe.py)"
        if probe.listening
        else f">> Qt probe: port {port} is taken",
        flush=True,
    )
    return probe
