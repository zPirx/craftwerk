## CHECKOUT 383..385 — 2026-06-09 — Agent loop discipline + Qwen sampling fix; RETEST pending
BATON IS A CLAIM. Run ./session_start.sh (SS11) FIRST.
SS11 contradicts this -> SS11 WINS; fix this baton before building.

STATUS:    Problem B CLOSED at code level. The captured thinking trace showed the ~1min
           loss was ~80% reasoning churn ("Done. Wait."), not re-reads. Roots: (1)
           stream_llama hardcoded temperature 0.3 — Qwen3 thinking mode loops under
           near-greedy sampling -> 384 sends Qwen-spec sampling (options-overridable),
           drops dead thinking_budget_tokens; models YAML presence_penalty -> 1.0. (2) no
           after-edit ground truth -> 383: core.md Edit-state discipline + rules-1/2
           scope note, shell-sed-edit skill, replace_text changed-region echo.
           convert_to_llm was ALREADY thinking-clean — history feedback was a false lead.
FRONTIER:  RETEST the loop fix in a real session: restart llama-server (picks up YAML),
           TRUE app relaunch (in-app Restart does not reload Python). Rerun the
           sed-translation test: expect short thinking, no "Done. Wait." spirals, agent
           citing the replace_text echo instead of re-reading. THEN back to ROADMAP SS8
           order — or SS9 PRIORITY ZERO persistence confirm if still open.
DECISIONS OWED: none (auto-reload dirty-buffer guard stays parked in SS9).
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "Edit-state discipline" src/dev_center/core/prompts/core.md
           grep -n "presence_penalty" src/dev_center/core/ai_client.py
           ls src/dev_center/core/skills/shell-sed-edit/
CONCEPTS TO GREP:
           engineering-lessons.md — owes 3 entries: greedy-sampling thinking loops;
           smoke must not match its own comment; sampling-before-architecture.
PATCH-LOG RANGE:
           README_patches blocks 383..384 (385 = checkout/roadmap, no behavior).
PRESET (<=4 files):
           docs/ROADMAP_V10.md, src/dev_center/core/ai_client.py,
           src/dev_center/core/prompts/core.md, docs/USER_TODO.md
DO-NOT:    - In-app Restart does NOT reload patched Python — true relaunch only.
           - Never lower temperature for "deterministic" agent runs — 0.3 WAS the bug.
           - replace_regex/apply_patch have no echo yet; do not claim they do.
ACTED ON USER_TODO:
           agent sed/grep re-read discipline — root-caused + fixed (383/384), retest
           pending. Item stays; the human deletes it (SS9).

