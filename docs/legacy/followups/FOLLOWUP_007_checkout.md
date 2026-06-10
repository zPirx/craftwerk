## CHECKOUT 386..389 — 2026-06-09 — live-diff race fixed + thinking router; RETEST is the frontier
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this -> §11 WINS; fix this baton before building.

STATUS:    Live-diff mangle ROOT-CAUSED + fixed (386: non-coalesced watcher debounce
           -> load_script mid-typewriter; live-verified). Thinking router shipped
           (387: skill frontmatter thinking: off -> enable_thinking=False +
           0.7/0.8 preset; 388: 6 skills off, path-conv dedup, text-edit skill).
FRONTIER:  RETEST in a real session (true relaunch): (a) translate-paragraph via
           text-edit — expect NO thinking trace, one surgical replace_text,
           echo-trust, no write_file; (b) bare edit (no skill) still thinks —
           if the agent rarely self-enters skills, add a core.md routing hint;
           (c) live-diff: agent edit + external sed animate ONCE. THEN §9
           PRIORITY ZERO persistence confirm, then ROADMAP §8 order.
DECISIONS OWED: none.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "thinking" src/dev_center/core/skills.py
           grep -n "_skill_sampling" src/dev_center/core/ai_client.py
           grep -n "_reload_pending\|_cancel_live_typing\|live_diff_cap" src/dev_center/ui_qt/components/workspace.py
CONCEPTS TO GREP:
           skill-system.md (owes: thinking-routing section, 387/388) ;
           engineering-lessons.md (owes: per-signal debounce lesson, 386 + the
           383/384 entries still unpaid).
PATCH-LOG RANGE:
           README_patches blocks 386..388 (389 = checkout, no behavior).
PRESET (<=4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/ai_client.py,
           src/dev_center/ui_qt/components/workspace.py, docs/USER_TODO.md
DO-NOT:    - In-app Restart does NOT reload Python — true relaunch only.
           - Never lower temperature for thinking-mode runs (0.3 WAS the 384 bug);
             0.7/0.8 is the NON-thinking preset only.
           - Do not claim bare (skill-less) edits are non-thinking — they are not.
ACTED ON USER_TODO:
           none (two user-reported bugs logged to ROADMAP §9: preset-on-restart
           explorer selection; export.txt selected-files tree).
NEXT AFTER RETEST (logged ROADMAP §9 "Agent-eval cluster", patch390):
           (a) agent regression harness — canned tasks assert trace shape, retest
           trace = first case; (b) no-think heuristic for skill-less edit turns
           (only if agent doesn't self-enter skills); (c) `trace` debug channel
           (thinking tokens / tool seq / re-reads per turn).
NEXT GOAL (decided this session, ROADMAP §9 "Harness-stability skill cluster"):
           make the agent self-verifying. Order: 1. PRIORITY ZERO persistence +
           pip install pytest-qt (guard currently INERT) -> 2. retest 387 ->
           3. sandbox jail -> 4. verify-run skill (edit->test->fix loop) ->
           5. eval harness -> 6. git-ops + code-debug skills. Curation-policy
           ladder + restore-fork semantics logged as design stubs (§9).

