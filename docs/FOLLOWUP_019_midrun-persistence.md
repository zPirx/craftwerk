## CHECKOUT 495-508 - 2026-06-12 - live panels + the 503 unmasking cascade
FOLLOWUP_ID: 019_midrun-persistence   PREV: 018_refresh-button-audit
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    Refresh-button audit DONE (4 buttons dead, feeds proven; inspector
           button survives). Span attribution FIXED (dead ~300 patches) +
           segfault root-caused (setItemWidget-detached UB) + 2 latent
           NameErrors (json/Path). [active] marker + span meta row live.
           Per-tool refresh hook VERIFIED firing - panels still stale mid-run
           because persistence is once-per-run. tests/test_skill_spans.py in.
FRONTIER:  MID-RUN PERSISTENCE (ROADMAP s9 block, settled facts inside):
           502 debounce -> save_turns(service.messages) BEFORE refresh.
           ASSUMPTIONS TO VERIFY FIRST:
           1. msg.id is stable/present on in-flight tool_result messages
              (idempotency hinges on it) - probe before wiring.
           2. save_turns mid-run can't race _persist_chat at _on_finish
              (same thread? GUI router vs _on_finish - confirm).
           3. partial assistant turns (still streaming) must be EXCLUDED
              or save-skipped - check _row_from_message on a partial.
           4. inspector joins the debounce (visibility-gated, off-thread).
DECISIONS OWED: restore action home (inspector right-click vs ctx-files
           panel vs select-enabled button); show last CLOSED span in detail?
           skill categories (single vs tags, F10).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "_persist_chat\|service.messages" src/dev_center/ui_qt/agent_controller.py
           grep -n "def _row_from_message" src/dev_center/core/session_store.py
           grep -rn "except Exception:\s*$" src/dev_center/core/*.py | head  # 503-class sweep
CONCEPTS TO GREP:
           append-only-spine (mid-run writes ARE spine-legal - confirm s
           refs); engineering-lessons (owes 495-507: UB-attach, consumer
           audit, loud-except).
PATCH-LOG RANGE:
           README_patches blocks 495..507 (+508 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, ui_qt/agent_controller.py,
           core/session_store.py, tests/test_skill_spans.py
DO-NOT:    - no second persistence path (one save_turns, more call sites)
           - do NOT "fix" empty-shell spans in store_skills - they are real
           - REREAD orphan-id render bug is its OWN session (chat JS + store)
           - probe msg.id stability BEFORE wiring the debounce persist
ACTED ON USER_TODO: none
