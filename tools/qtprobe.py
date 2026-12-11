#!/usr/bin/env python3
"""Read the running craftwerk window through its Qt probe, which ./run.sh --debug opens on 127.0.0.1:9224.

    python tools/qtprobe.py window
    python tools/qtprobe.py widget settings_panel.bench_section.table
    python tools/qtprobe.py tree settings_panel.bench_section [--depth 2]
    python tools/qtprobe.py shot settings_panel [--content] [--out DIR]
    python tools/qtprobe.py resize WIDTH [HEIGHT]

A path is a dotted attribute path from the window. shot saves PNG slices 1400 px tall into DIR (a new temporary
folder by default); --content shoots a scroll area's whole content instead of the part in view. CW_QT_PROBE_PORT
overrides the port. Standard library only.
"""
import argparse
import json
import os
import socket
import sys
import tempfile


def ask(req, port=None, timeout=30):
    """Send one request -> the reply dict."""
    port = int(port or os.environ.get("CW_QT_PROBE_PORT") or 9224)
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
        s.sendall((json.dumps(req) + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    return json.loads(data)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python tools/qtprobe.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="op", required=True)
    sub.add_parser("window")
    for name in ("widget", "tree", "shot"):
        p = sub.add_parser(name)
        p.add_argument("path", nargs="?", default="")
        if name == "tree":
            p.add_argument("--depth", type=int, default=1)
        if name == "shot":
            p.add_argument("--content", action="store_true")
            p.add_argument("--out")
    rs = sub.add_parser("resize")
    rs.add_argument("width", type=int)
    rs.add_argument("height", type=int, nargs="?")
    a = ap.parse_args(argv)
    req = {k: v for k, v in vars(a).items() if v is not None}
    if a.op == "shot":
        req["out"] = os.path.abspath(a.out or tempfile.mkdtemp(prefix="qtprobe-"))
    try:
        r = ask(req)
    except OSError as e:
        print(f"no Qt probe answers ({e}): start craftwerk with ./run.sh --debug", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=1))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
