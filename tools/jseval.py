#!/usr/bin/env python3
"""Eval JS in the running app's CHAT view via CDP. Usage:
  ./run.sh --debug          (terminal 1)
  python tools/jseval.py '<js-expression>'        (single quotes - bash !-expansion)
  python tools/jseval.py --list                   (show all page targets)
Gotcha: the app runs MULTIPLE web views; we probe each for #chat."""

import json
import asyncio
import urllib.request
import sys


async def _eval(url, expr):
    import websockets

    ws = await websockets.connect(url, max_size=None)
    await ws.send(
        json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": expr, "returnByValue": True}})
    )
    r = json.loads(await ws.recv())["result"]["result"]
    await ws.close()
    return r


async def main():
    pages = [p for p in json.load(urllib.request.urlopen("http://127.0.0.1:9223/json")) if p.get("type") == "page"]
    if "--list" in sys.argv:
        for i, p in enumerate(pages):
            print(f"  [{i}] {p.get('title', '?')[:40]!r}  {p.get('url', '?')[:60]}")
        return
    target = None
    for p in pages:
        r = await _eval(p["webSocketDebuggerUrl"], "!!document.getElementById('chat')")
        if r.get("value") is True:
            target = p
            break
    if target is None:
        print("!! no target with #chat found - run --list")
        return
    expr = sys.argv[1] if len(sys.argv) > 1 else "document.title"
    r = await _eval(target["webSocketDebuggerUrl"], expr)
    print(r.get("value", r.get("description", r)))


asyncio.run(main())
