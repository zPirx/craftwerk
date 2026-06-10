## CHECKOUT 403..409 - 2026-06-10 - V11 restructure; frontier = G1 sandbox jail
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    V10 frozen -> docs/legacy/; ROADMAP_V11 + READ_FIRST rewritten
           (artifacts). New: Phase G (security/openness), F6-F9 (MCP-first
           plugins, blind-DOM web, diagnostics, prompt diet), s0.2 redaction
           = supersede+delete, s0.4 privacy identity. Hygiene closed: 403/403b
           back-edge + docstring-import scar, 404 rollup invoke-assert at step
           zero, 405 core.md span/intent/one-reply, 406 agent_instructions
           rewrite + interim guardrail, 409 concept sync (all stamps 406).
           387/383 retest CLOSED live. USER_TODO reset (archive in legacy).
FRONTIER:  G1 sandbox jail - ONE pre-execution interceptor EXTENDING the
           existing gate (never a second): pure policy module first (default-
           deny writes outside project root; embedded default test_agent/ +
           .dev_center/), then wire into the gate, then adversarial poke.
DECISIONS OWED: license (G4, PARKED); G3 stage-2 encryption = design-lock later.
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           grep -n "_jail" src/dev_center/core/file_tools.py
           grep -n "agent_mode\|write_authority" src/dev_center/core/file_tools.py src/dev_center/core/tool_registry.py | head -20
           grep -n "workdir" src/dev_center/core/tool_registry.py
CONCEPTS TO GREP:
           skill-system.md s4.2 (the ONE gate - disk mechanism);
           engineering-lessons.md s5.13-5.18 (fresh); ROADMAP_V11 s8-G1 spec.
PATCH-LOG RANGE:
           README_patches block 403..409
PRESET (<=4 files):
           docs/ROADMAP_V11.md, src/dev_center/core/file_tools.py,
           src/dev_center/core/tool_registry.py, docs/USER_TODO.md
DO-NOT:    - G1 EXTENDS the one gate; a second gate is a s7 violation.
           - V11/READ_FIRST are ASCII-only; keep them that way.
           - session_start.sh self-asserts rollup; if its INVOKE-CHECK 403
             block fails, that IS the bug - do not patch around it.
           - In-app Restart does NOT reload Python (true relaunch only).
ACTED ON USER_TODO:
           inbox was reset by the human this checkout; all prior live items
           carried into V11 s8/s9 (tagged #N); parked #2/#42 archive-only.
