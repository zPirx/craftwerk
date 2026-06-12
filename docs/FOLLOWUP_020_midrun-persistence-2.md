## CHECKOUT 509-515 - 2026-06-12 - unload-delay hunt closed; back to mid-run persistence
FOLLOWUP_ID: 020_midrun-persistence-2   PREV: 019_midrun-persistence
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    Detour session: remove-click 476ms -> ~25ms (3 stacked causes:
           N+1 sqlite/disk per row 511, full re-tokenize on memo miss 512,
           5x duplicate panel refresh 514). All probes reverted. Baton-019
           frontier UNTOUCHED but de-risked: assumptions 1+2 answered.
FRONTIER:  MID-RUN PERSISTENCE (ROADMAP s9, updated block): wire the 502
           debounce -> save_turns(service.messages) BEFORE refresh.
           SETTLED: msg.id born at construction (idempotency safe);
           debounce + _on_finish same GUI thread (no race).
           REMAINING Q: is the streaming assistant msg IN service.messages
           while content still mutates? If yes -> exclude last msg while
           agent_thread.isRunning(). Grep agent_service.py DIRECTLY (the
           prior B/C grep silently resolved the wrong file - verify the
           filename first, then grep).
           SECOND FIX QUEUED: token-counter/file-view desync on UNLOAD
           (s9, still open - the unload path skips part of the refresh
           trio; NOT fixed by 509-514, which only made the trio fast).
DECISIONS OWED: skill-store gap audit scope (own session? -> s9 item);
           restore-action home + closed-span detail (carried from 019).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           ls src/dev_center/core/agent_service.py
           grep -n "messages.append\|AssistantMessage(\|content +=" src/dev_center/core/agent_service.py
           grep -n "_panel_debounce_fire" -A 15 src/dev_center/ui_qt/agent_controller.py
CONCEPTS TO GREP:
           append-only-spine (mid-run writes spine-legal);
           engineering-lessons (owes 509-514: origin-tag lesson, N+1 class,
           immutability-as-cache-proof - s3 ledger debt grows)
PATCH-LOG RANGE:
           README_patches blocks 509..514 (+515 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/agent_controller.py,
           core/agent_service.py, core/session_store.py
DO-NOT:    - no second persistence path (one save_turns, more call sites)
           - probe the streaming-msg question BEFORE wiring the debounce
           - do NOT chase the 40x tree-build anomaly (MOOT, logged s9)
           - REREAD orphan-id render bug stays its OWN session
ACTED ON USER_TODO: none
