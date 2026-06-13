## CHECKOUT 536-546 - 2026-06-13 - eviction pipeline landed; panel rebuild + crash next
FOLLOWUP_ID: 023_panel-rebuild-crash   PREV: 022_copymode-persist-theming
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    Unload/restore/replay eviction pipeline BUILT+VERIFIED (536-546):
           tcid reuse, unload=evict+grey, pair fold, memo+status, precedence,
           replay re-grey, restore un-grey, red/green buttons, bulk stale
           (650->59ms). tests/test_unload_evict.py (5 passing).
FRONTIER:  ctx-files panel incremental rebuild (refresh ~790ms = full tree
           rebuild; probes 544/545 LIVE and prove it). Then crash hunt
           (QThread destroyed on rapid restores; _tok/_insp guarded - run
           under faulthandler, suspect _StoreScanThread/close path).
DECISIONS OWED: restore semantics (all 147 historical copies vs newest-only;
           check counter after wide restore); evicted rows' SECTION (still
           under 'Folded' header); detail-pane same-selection fix (anchor
           facts owed: sed skill_store.py 200-245); legend text; container
           're-read' menu item.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "ROWS-PROBE\|REFRESH-PROBE\|_t544\|_t545" src/dev_center/ui_qt/agent_controller.py
           grep -n "def refresh" src/dev_center/ui_qt/components/active_files.py
CONCEPTS TO GREP:
           context-management (eviction overlay now user-facing; s5/s7);
           engineering-lessons (owes: seq-keyed-cache-blind-to-UPDATE,
           probe-verdict-gating, 519-class freeze-after-handler)
PATCH-LOG RANGE:
           README_patches blocks 536..546
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/components/active_files.py,
           ui_qt/agent_controller.py, core/store_files.py
DO-NOT:    - do NOT remove 544/545 probes before the rebuild fix is measured
           - crash fix needs reproduction first, not a blind guard
           - restore-semantics change touches LLM context size - own patch
ACTED ON USER_TODO: none
