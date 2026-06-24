## CHECKOUT 567-570 - 2026-06-13 - skill-store detail fixed; restore semantics next
FOLLOWUP_ID: 025_restore-semantics   PREV: 024_skillstore-detail-restore-semantics
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    024 frontier CLOSED: detail pane live on every refresh (567) +
           manual unload/reload refresh the store panel directly (569; the
           556 run-gate severs the debounce leg off-run). Probe 568 removed.
FRONTIER:  restore semantics DECISION + build: reload_file_manual targets ALL
           historical copies of a file (147 for one, ic 0+2 by design) -
           newest-only vs all; check counter before/after a wide restore
           (context balloon risk). Own patch per 024 DO-NOT.
DECISIONS OWED: restore semantics (above); evicted rows' SECTION (under
           'Folded'); legend text; container 're-read' menu item; py-spy
           setcap as documented setup step?
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "reload_file_manual\|newest_incontext" src/dev_center/ui_qt/agent_controller.py src/dev_center/core/store_files.py
           grep -n "evict_turns\|in_context" src/dev_center/core/store_files.py | head
CONCEPTS TO GREP:
           context-management s5/s7 (restore semantics, eviction overlay);
           engineering-lessons (still owes 547-563 entries)
PATCH-LOG RANGE:
           README_patches blocks 567..569
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/agent_controller.py,
           core/store_files.py, core/session_store.py
DO-NOT:    - restore-semantics change touches LLM context size - check the
             counter before/after; one patch, no band-aids
           - tokenizer/count memos (548/553/560/562) load-bearing - respect
             invalidation keys
ACTED ON USER_TODO: none

## UPDATE 2026-06-24: FRONTIER CHANGED -> agentcore extraction
Restore semantics is DEFERRED. New frontier: extract the agentic core as a standalone
`agentcore` package that both dev-center and rldeck depend on (ends the two-fork
divergence). READ docs/AGENTCORE_EXTRACTION.md (the plan-of-record) FIRST.
First action: confirm host import edges (grep ui_qt/ -> core), then rename
src/dev_center/core/ -> agentcore/ as a sibling package, fix imports, prove dev-center
runs unchanged. Pure packaging, low risk (core is already 100% UI-clean).
