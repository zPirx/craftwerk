## CHECKOUT 423..445 - 2026-06-10 - G2-1 shipped; UX sprint closed; frontier = G2-2 boundary redaction
FOLLOWUP_ID: 010_g2-boundary-redaction   PREV: 009_g2-secret-hygiene
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    G2-1 deny-list BUILT+tested (423/424, headless pytest). Session then
           went USER-DIRECTED UX: server-log tail+indicator (425-430), wheel
           guard v2 (431-435), settings persistence + ghost root-cause
           (436-444). G2-2..6 untouched. READ_FIRST gained s16 (machine
           facts + scars); s11 WRITE_TOOLS assert now positive.
FRONTIER:  G2-2 boundary redaction: entropy + known-format scan (AWS/GH/JWT/
           private-key headers) on read_file/search/bash OUTPUT before context/
           spine; [REDACTED:<sha1-8>]; per-project off-switch; llama-server.log
           + debug logs in scope. Detection core SHARED with G2-5 protect-scan.
DECISIONS OWED: license (G4 PARKED); G3 stage-2 design-lock later.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "def check_read\|DEFAULT_IGNORE" src/dev_center/core/sandbox_policy.py
           grep -n "class ReadFileTool\|class ExecuteBash\|ToolResult(content" src/dev_center/core/tool_registry.py | head
           grep -n "READ_TOOLS\|patch423" src/dev_center/core/tool_registry.py
CONCEPTS TO GREP:
           context-management s6 (scrub ethics, G2-3 next); READ_FIRST s16 (NEW)
PATCH-LOG RANGE:
           README_patches block 423..444 (+445 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, src/dev_center/core/sandbox_policy.py,
           src/dev_center/core/tool_registry.py, tests/test_sandbox_policy.py
DO-NOT:    - .dev_center/ignore: agent-append-only by design; NO negation ever.
           - settings.py is now 4-mechanism dense (collapse persist, wheel
             guard, grip, watchdog hits) - re-grep anchors, no memory (the 428
             scar applied to THIS session's own code).
           - Redaction = tool-BOUNDARY transform, never a stored-row mutation
             (s0.2); detection core must be ONE module (G2-5 is consumer #2).
           - pytest for the detection core ships WITH it (s16 rule).
ACTED ON USER_TODO: none (inbox empty this session)
