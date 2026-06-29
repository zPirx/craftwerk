## CHECKOUT 571-578 - 2026-06-24 - agentkern extraction (boundary+contract+first port DONE)
FOLLOWUP_ID: 026_agentkern-extraction   PREV: 025_restore-semantics
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:
  MAJOR session - the agentic core was EXTRACTED into a standalone pip package.
  - src/dev_center/core/ -> repo-root `agentkern/` (572 move, 573 in-core self-imports,
    576 rename from the placeholder 'agentcore'). `pip install -e ./agentkern` into
    dev-center's env. App runs UNCHANGED (verified python run.py).
  - Public host contract DECLARED in agentkern/__init__ (575): __all__ = 12 public
    modules + the subscribe/emit bus doc. The bus ALREADY existed; ZERO write-path leaks.
  - FIRST rldeck->agentkern feature ported: CleanupDuplicatesTool (577) - proves the
    extraction premise (one tool, both hosts).
  - READ_FIRST gained scars (571 rldeck-port scars; 574 wholesale-move + pager scars).
  - ROADMAP_V11 now carries Phase H (578).
  - patch579 (infra, OFF-frontier): ensure_repo no longer clobbers a target repo's
    git identity (was committing external projects as the agent). FRONTIER unchanged.

CRITICAL FACTS (do not relearn the hard way):
  - ENGINE PACKAGE NAME = `agentkern`. RESERVED on PyPI (https://pypi.org/project/agentkern/).
    CLOSED - never rename. Chosen after agentcore/corespine/agentkernel/agentbase were all
    taken (the genre namespace is being strip-mined - agentcore taken 3 DAYS before us,
    corespine 3 HOURS). LESSON: reserve a pip name EARLY via one `twine upload`; do not
    leave a good name unclaimed.
  - `agentpit` is RESERVED too, as a PRODUCT-name candidate (the app, not the engine).
    0.0.0 up; product naming DEFERRED to launch - zero code impact, decide later.
  - PyPI metadata (description/README) is IMMUTABLE per version - to change the page you
    upload a NEW version (e.g. 0.0.1). No web edit button.
  - agentkern lives at REPO ROOT, not under src/. run.py only puts src/ on sys.path, so
    `import agentkern` resolves ONLY via the `-e` install. After ANY move/rename: reinstall
    (`pip install -e ./agentkern`) or imports fail and it looks like a break.
  - PyPI tokens are secrets - one was leaked into chat this session; if not already done,
    REVOKE it (PyPI Account -> API tokens) and keep the replacement only in ~/.pypirc (chmod 600).

FRONTIER:  Phase H3 - bidirectional merge (the hard part). NEXT port: ephemeral
  introspection sweep + turn-end size cap (RLDECK_LEARNINGS s1). EACH touches
  ai_client.AgentLoop's message-append path -> OWN patch, NOT stacked. Read rldeck
  source FIRST (patches 126 ephemeral-sweep, 136 size-cap) - port from source, not spec.

DECISIONS OWED:
  - product name (agentpit vs other) - launch-time, not now.
  - ephemeral-sweep: which tool results count as EPHEMERAL in agentkern's set
    (rldeck's EPHEMERAL_TOOLS = manifest/status/summary reads); size-cap token ceiling
    (rldeck used 8k, measured with count_text NOT count_message - 45% JSON undercount).

START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
  # rldeck side (read-only - port reference), run in the rldeck terminal:
  grep -rn "EPHEMERAL_TOOLS\|ephemeral\|append_message\|turn.end\|size.cap" apps/rldeck/api/services/autopilot_manager.py | head
  # agentkern side (where the sweep hooks), run in the dev-center terminal:
  grep -n "def append\|append_message\|def run\|_execute_tools\|EPHEMERAL\|tool_result" agentkern/ai_client.py | head
  grep -n "def evict_turns\|def restore_evicted" agentkern/store_files.py
CONCEPTS TO GREP:
  context-management s1 (auto-hygiene/curation ladder), s5 (eviction overlay);
  AGENTCORE_EXTRACTION s7 (bidirectional merge), RLDECK_LEARNINGS s1.
PATCH-LOG RANGE:
  README_patches blocks 574..578 (this session: 571-578; 571 prior in 133-block file).
PRESET (<=4 files):
  docs/AGENTCORE_EXTRACTION.md, docs/RLDECK_LEARNINGS_FOR_DEVCENTER.md,
  agentkern/ai_client.py, agentkern/store_files.py
DO-NOT:
  - do NOT stack the two loop-touching ports in one patch (append path is delicate).
  - do NOT rename agentkern. Ever.
  - do NOT edit rldeck's tree from a dev-center session (cross-repo; can't anchor-patch).
  - do NOT skip the `-e` reinstall after any agentkern move.
  - measure sizes with count_text, not count_message (the 45% JSON undercount, RLDECK s1).
ACTED ON USER_TODO: none
