## CHECKOUT 484..489 - 2026-06-11 - theme.py + ctx-tree rebuild + stage NameError fix
FOLLOWUP_ID: 016_ctxfiles-reread-batch   PREV: 015_theming-refactor
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    484 theme.py+test; 485 ctx-files QTreeWidget rebuild (probe-
           validated); 486/486b action columns; 487 log wording; 488 probe
           (STILL APPLIED - 490 removes it); 489 ROOT-CAUSE: stage save_turns
           NameError since store decomposition - panel stages wrote NOTHING.
FRONTIER:  490 ctx-files re-read batch (ROADMAP s9 UI/lifecycle, top item):
           remove PROBE488; re-read-all btn; unchanged-skip + stale-vs-disk
           hash indicator (ONE algorithm); displayed-name sort fix; stage
           warnings -> System Log. THEN the theming core session (s9 spec,
           now items 1-7).
DECISIONS OWED: stale indicator look (amber dot vs 'stale' text in status col)
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "PROBE488" src/dev_center/ui_qt/agent_controller.py
           grep -n "def refresh_file_manual\|def stage_file_from_path" src/dev_center/ui_qt/agent_controller.py
           grep -n "_keys = {0" src/dev_center/ui_qt/components/active_files.py
CONCEPTS TO GREP:
           engineering-lessons (owes 484-489: probe-the-widget-claim;
           takeChildren drops itemWidgets; swallowed-warning hid a NameError
           ~160 patches; probe-filtered-like-the-panel blind spot) +
           skill-system backlog (4th reminder).
PATCH-LOG RANGE:
           README_patches blocks 484..489
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/components/active_files.py,
           ui_qt/agent_controller.py, core/store_files.py
DO-NOT:    - unchanged-skip lives in the CONTROLLER refresh path (one
             algorithm w/ the stale indicator) - not in the panel.
           - store_files must NEVER top-import session_store (cycle; 489
             used lazy import).
           - s16: re-read-all is stateless (no persistence needed); stale
             indicator is computed, not stored.
ACTED ON USER_TODO: none (all session reqs -> ROADMAP s9 + this baton)
