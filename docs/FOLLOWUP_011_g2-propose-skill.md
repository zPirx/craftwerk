## CHECKOUT 446..450 - 2026-06-11 - G2-2..5 shipped; frontier = G2-6 propose_skill
FOLLOWUP_ID: 011_g2-propose-skill   PREV: 010_g2-boundary-redaction
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    G2-2 boundary redaction (446: secret_scan core + ONE-gate hook +
           log tail, 8 tests), G2-3 scrub (447: supersede+delete on SAME
           event_id, 4 tests), G2-4 protect_paths (448: one-way, decorator-
           registered), G2-5 protect-scan skill (449). Roadmap merged (450).
FRONTIER:  G2-6 propose_skill: drafts -> .dev_center/pending_skills/
           (jail-writable, loader-INERT by location) + pending_tasks
           kind='skill_install'; install = human one-click (F10 skill store
           panel is the UI home - may pull F10 v1 forward).
DECISIONS OWED: license (G4 PARKED); G3 stage-2 design-lock later;
           does G2-6 ship backend-only or with minimal approval UI?
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "pending_tasks\|kind='skill_install'" src/dev_center/core/*.py
           grep -n "def discover_skills\|_load_skill_file" src/dev_center/core/skills.py
           grep -n "pending_skills" src/dev_center/core/sandbox_policy.py
CONCEPTS TO GREP:
           skill-system (agent AUTHORS never ENACTS, s2); READ_FIRST s16
PATCH-LOG RANGE:
           README_patches block 446..449 (+450 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, src/dev_center/core/skills.py,
           src/dev_center/core/tool_registry.py, src/dev_center/core/sandbox_policy.py
DO-NOT:    - pending_skills/ MUST be loader-inert by LOCATION (discover_skills
             must not walk it) - verify the walk roots before placing the dir.
           - registration = @registry.register decorator (448 scar; never
             assume instantiation-line registration).
           - a drafted SKILL.md is stored prompt-injection surface: install
             requires human approval even for read-only skills (s2).
ACTED ON USER_TODO: none (inbox empty)
