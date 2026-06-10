## CHECKOUT 392..402 — 2026-06-10 — compaction-bar UX + L2 root-cause closed; PRIORITY ZERO CLOSED
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this -> §11 WINS; fix this baton before building.

STATUS:    PRIORITY ZERO persistence CONFIRMED (turns survived relaunch; 383
           echo-trust seen live). THE L2 failure root-caused: missing
           `import json as _json` in store_compaction (399, the 335/336 class
           again — found via headless probe, stubbed LLM). Bar closes on error
           (394), L2 styled at birth (397), real token counts (397/400), button
           sum (398), in-place birth + superseded-bar removal (401), braille/
           decimal chrome (392/393/395/396). session_start self-activates venv.
FRONTIER:  1. text-edit skill NO-THINK retest (the unpaid half of 387);
           2. store_compaction<->session_store decouple (TWICE-due) + §11
              rollup_summaries invoke-assert; 3. core.md post-tool one-liner;
           THEN Token-Inspector polish cluster (§9, 7 user items) / harness
           ladder (sandbox jail -> verify-run).
DECISIONS OWED: none (inspector grey-state -> tooltip AGREED; bar-tooltip-not-
           label for #10 AGREED).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "suspend" src/dev_center/ui_qt/components/chat.py
           sed -n '120,165p' src/dev_center/core/session_store.py   # _message_from_row + _serialize_tool_calls bodies (decouple)
           grep -n "_json\." src/dev_center/core/store_compaction.py
CONCEPTS TO GREP:
           engineering-lessons.md (owes 5 entries: 383/384/386 set + 394 error-
           paths-close-UI-state + 399 invoke-the-keystone);
           context-management.md (owes L2 mechanics 397-401).
PATCH-LOG RANGE:
           README_patches block 392..401 (+402 = roadmap checkout, no behavior).
PRESET (<=4 files):
           docs/ROADMAP_V10.md, src/dev_center/ui_qt/assets/chat_render.js,
           src/dev_center/core/store_compaction.py, docs/USER_TODO.md
DO-NOT:    - In-app Restart does NOT reload Python — true relaunch only.
           - .tpl/Monaco changes invisible until Download-Offline-Monaco rebuild.
           - Never import store_compaction before session_store until decoupled.
           - grep assets/ with --exclude="*.min.js" (vendor noise).
ACTED ON USER_TODO:
           live-diff + agent-discipline items verified live this session (bare-
           edit half); compaction UX items shipped 392-401; the human deletes.
