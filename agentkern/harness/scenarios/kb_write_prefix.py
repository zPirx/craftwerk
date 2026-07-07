"""KB-write prefix stability: scripted save_finding mid-run, then a second LLM
call. Asserts ZERO prefix_break kind=messages (PROBE933 client-side hash).
Server-side PP cost is a --live concern, NOT asserted (874 scar).
Run: PYTHONPATH=src python3 agentkern/harness/scenarios/kb_write_prefix.py"""
import sys
from agentkern.harness.driver import HarnessRun, ScriptedLLM

def run(live=False):
    script = ScriptedLLM([
        [["tool_start", {"id": "s1", "name": "save_finding", "index": 0}],
         ["tool_arg", {"index": 0, "chunk":
          '{"path": "agentkern/config.py", "title": "probe", '
          '"body": "dc_dir resolves .craftwerk first."}'}]],
        [["text", "finding saved, done."]],
    ])
    with HarnessRun(script=script, live=live) as h:
        tr = h.run("read config and save a finding")
    called = "save_finding" in tr.tool_sequence()
    breaks = [e for e in tr.of_type("prefix_break")
              if isinstance(e.data, dict) and e.data.get("kind") == "messages"]
    print("save_finding_called:", called, "| message_prefix_breaks:", len(breaks))
    for e in breaks[:3]:
        print("  break:", e.data)
    ok = called and not breaks
    print("✅ PASS" if ok else "❌ FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(run(live="--live" in sys.argv))
