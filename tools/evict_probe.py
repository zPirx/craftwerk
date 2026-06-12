#!/usr/bin/env python3
"""Automated evict-pipeline probe: store -> DOM -> markToolEvicted -> verify.
Run with app on ./run.sh --debug. Usage: python tools/evict_probe.py <path-substr>"""
import sys, json, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

def jseval(expr):
    r = subprocess.run([sys.executable, str(ROOT / "tools/jseval.py"), expr],
                       capture_output=True, text=True, timeout=15)
    return (r.stdout or r.stderr).strip()

def main():
    p = sys.argv[1] if len(sys.argv) > 1 else "text_for_sorting"
    from dev_center.core.store_db import connect
    c = connect()
    rows = c.execute(
        "SELECT t.tool_calls_json, COALESCE(t.in_context,1), e.seq "
        "FROM chat_turns t JOIN events e ON e.id=t.event_id "
        "WHERE e.session_id='qt_session' AND t.path LIKE '%'||?||'%' "
        "AND t.role='tool_result' ORDER BY e.seq DESC", (p,)).fetchall()
    c.close()
    if not rows:
        print("ABORT: no tool_result rows match %r" % p); return
    newest = rows[0]
    tcid = (json.loads(newest[0] or "{}") or {}).get("tool_call_id")
    print("target: tcid=%s ic=%s seq=%s (of %d rows)" % (tcid, newest[1], newest[2], len(rows)))
    # 1. node present + class BEFORE
    before = jseval('(function(){var n=document.getElementById(%s);'
                    'return JSON.stringify({node:!!n, cls:n?String(n.className):null})})()'
                    % json.dumps(tcid))
    print("DOM before:", before)
    # 2. fire markToolEvicted DIRECTLY (tests the JS half in isolation)
    fired = jseval('(function(){if(!window.markToolEvicted)return"NO FN";'
                   'markToolEvicted(%s,"PROBE-STUB");'
                   'var n=document.getElementById(%s);'
                   'return JSON.stringify({cls:n?String(n.className):null,'
                   'txt:n?n.textContent.slice(0,60):null})})()'
                   % (json.dumps(tcid), json.dumps(tcid)))
    print("after direct markToolEvicted:", fired)
    print("VERDICT: if cls changed/greys -> JS half OK, Python push is the gap;"
          " if unchanged -> markToolEvicted broken for this node (batch nesting).")

if __name__ == "__main__":
    main()
