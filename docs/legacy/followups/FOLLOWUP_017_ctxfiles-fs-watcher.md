## CHECKOUT 490 - 2026-06-11 - ctx-files re-read batch
FOLLOWUP_ID: 017_ctxfiles-fs-watcher   PREV: 016_ctxfiles-reread-batch
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    490 COMPLETE + live-verified (skip works, batch works, warnings
           surfaced, 451 assert fixed - expect OK not !!). User verdict:
           stale glyph useless without live detection.
FRONTIER:  491 ctx-files filesystem watcher (ROADMAP s9 spec): controller-
           owned QFileSystemWatcher, path set rebuilt after each rows
           refresh, debounced singleShot -> refresh_active_files. THEN the
           refresh-button removal audit (all panels; verify signal source
           first). THEN theming core session (s9 items 1-7).
DECISIONS OWED: per-panel: which refresh buttons die first (audit output)
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "QFileSystemWatcher" -r src/dev_center/ | head
           grep -n "_disk_delta\|reread_stale_files" src/dev_center/ui_qt/agent_controller.py
           grep -n "refresh\b" src/dev_center/ui_qt/components/*.py | grep -i button
CONCEPTS TO GREP:
           engineering-lessons (owes 484-490 entries incl. 490 anchor-
           substring + re.sub-repl scars); context-management (G2 ptrs).
PATCH-LOG RANGE:
           README_patches block 490
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/agent_controller.py,
           ui_qt/components/active_files.py, ui_qt/shared/threads.py
DO-NOT:    - watcher NEVER constructed at import time (s16 pre-QApplication
             QTimer scar); lazy ensure_*() from GUI side.
           - QFileSystemWatcher drops a path on some editors' replace-on-
             save (rename+create) - re-add path after each fileChanged.
           - _disk_delta on GUI thread: watch for stutter; threads.py
             pattern is the escape hatch.
           - displayed-name sort fix still owed (NOT done in 490).
ACTED ON USER_TODO: none (watcher + button-removal reqs -> ROADMAP s9)
