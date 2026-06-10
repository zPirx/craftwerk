## CHECKOUT 410..422 - 2026-06-10 - G1 jail shipped; frontier = G2 secret hygiene
FOLLOWUP_ID: 009_g2-secret-hygiene   PREV: FOLLOWUP_009_v11-restructure-frontier-g1-sa
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    G1 sandbox jail BUILT+poked (411-414: policy module, ONE-gate wire,
           default ON, root coercion). Per-turn copy + menu hover system BUILT
           (415-420e). Live debug seam BUILT (run.sh --debug + tools/jseval.py,
           READ_FIRST s2.1). Followup split (410). docs/help/security.md.
FRONTIER:  G2 secret hygiene - build order: .dev_center/ignore deny-list honored
           at the G1 policy layer (read/search) -> protect_paths ONE-WAY tool ->
           boundary redaction (entropy+format scan, shared detection core) ->
           protect-scan skill -> scrub (supersede+delete, s0.2).
DECISIONS OWED: license (G4 PARKED); G3 stage-2 encryption design-lock later.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "def execute" src/dev_center/core/tool_registry.py | head -8
           grep -n "read_file\|search" src/dev_center/core/file_tools.py | head -15
           grep -n "POLICY_BEARING\|check_write" src/dev_center/core/sandbox_policy.py
CONCEPTS TO GREP:
           context-management s6 (deletion ethics for scrub); ROADMAP s8-G2;
           s11 stale WRITE_TOOLS assert (fix first, small).
PATCH-LOG RANGE:
           README_patches block 410..421 (+422 roadmap merge)
PRESET (<=4 files):
           docs/ROADMAP_V11.md, src/dev_center/core/sandbox_policy.py,
           src/dev_center/core/file_tools.py, src/dev_center/core/tool_registry.py
DO-NOT:    - .dev_center/ignore is POLICY-BEARING: readable by tools, writable
             ONLY via protect_paths append - never a general write path.
           - jseval args: SINGLE quotes (bash !-expansion scar).
           - chat_render.js carries 7 stacked-but-committed patches - any menu
             work re-greps anchors, no memory.
           - Concept sync owed (4 docs) - amend at next checkout touch.
ACTED ON USER_TODO: none (inbox empty this session)
