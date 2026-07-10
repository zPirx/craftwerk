#!/usr/bin/env python3
"""Probe: is thinking stripped end-to-end? Layers: settings key, convert_to_llm gate,
   live payload grep, RUNNING server flags (cmdline via /proc)."""
import json, pathlib, subprocess

sp = pathlib.Path.home() / ".config/craftwerk/settings.json"
d = json.loads(sp.read_text())
print(f"[1] settings key: {'PRESENT' if 'strip_thinking_from_history' in d else 'ABSENT'} value={d.get('strip_thinking_from_history')}")

from agentkern.ai_client import convert_to_llm, _strip_thinking_enabled, AssistantMessage
m = AssistantMessage(content="r"); m.thinking = "PROBE_TRACE_1045"
leak = any("PROBE_TRACE_1045" in json.dumps(x) for x in convert_to_llm([m]))
print(f"[2] convert_to_llm: strip_enabled={_strip_thinking_enabled()} synthetic_leak={leak}")

from agentkern.session_store import load_active_context
msgs = load_active_context("qt_session")
thinks = [t for t in (getattr(x, "thinking", None) for x in msgs) if t and len(t) > 40]
payload = json.dumps(convert_to_llm(msgs))
hits = sum(1 for t in thinks if t[:60] in payload)
print(f"[3] live assembly: {len(thinks)} thinking turns stored, {hits} in outgoing payload")

# [4] running server flags (pgrep + /proc cmdline - no server API needed)
try:
    pid = subprocess.check_output(["pgrep", "-f", "llama-server"], text=True).split()[0]
    cmdline = (pathlib.Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode())
    rp = "--reasoning-preserve" in cmdline
    print(f"[4] server pid {pid}: reasoning-preserve={'ON' if rp else 'off'}"
          f"{' | template: ' + cmdline.split('--chat-template-file')[1].split()[0] if '--chat-template-file' in cmdline else ''}")
except Exception as e:
    print(f"[4] server: not running / not found ({e})")

ok = not leak and hits == 0
print("verdict:", "client CLEAN" if ok else "client LEAKS",
      "+ server preserve", "ON (recall possible server-side)" if 'rp' in dir() and rp else "off")
