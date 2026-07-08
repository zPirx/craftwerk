## CHECKOUT 973-987 - 2026-07-08 - dev-center sweep + K7 DONE; frontier SACRED seam -> K1
FOLLOWUP_ID: 067_devcenter-seam-then-k1   PREV: 066_phase-k-k1
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    DEV-CENTER SWEEP + K7 (KB->findings) BOTH DONE (patches 973-987).
  - dev-center: paths(973), cosmetics+docker+git-prefix(974), .dev_center->.craftwerk
    project migration(975/976b), dead fallbacks removed(976), env
    DEV_CENTER_PROJECT_ROOT->CRAFTWERK_PROJECT_ROOT(977), docs data-dir + concept s9
    verify-blocks(978/979), --dev-center alias killed(986).
  - K7: prose+idents(980), evict_turns kwarg(981), kind='kb'->'finding'+migration(982),
    table kb_notes->findings(983), folder knowledge/->reference/ 5 projects(984/985).
  - SCHEMA now user_version 33, CONTRACT_VERSION 2. Stores migrate on next connect via
    _migrate (craftwerk confirmed live; rldeck/crowd-eye/dev-center/ztest migrate on
    their next open - SAME shared _migrate, single algorithm).
  - Roadmap s5/s7.2/s8.8/s9 updated (987). Patch-log 973-986 banked.

FRONTIER:  SACRED devcenter JS BRIDGE + SCHEME rename -> craftwerk. The ONLY unshipped
  sweep piece. FIVE COUPLED SITES, rename ATOMICALLY or the bridge logs MISSING and
  chat dies (jseval-visible ONLY, per READ_FIRST s2.1):
    1. agent_controller.py:1793  registerObject("devcenter", ...)
    2. chat_render.js:113         channel.objects.devcenter
    3. chat_render.js:1630/1652   'devcenter://show/' + 'devcenter://'+verb
    4. chat.py:28                 url.scheme() == "devcenter"
    5. chat_render.js:500/506/1856 window.devcenterConfig (JS-internal, grep-safe)
  NO QWebEngineUrlScheme.registerScheme exists (scheme matched by string only - no C++
  registration to sync). Target name: craftwerk (registerObject("craftwerk"),
  craftwerk://, channel.objects.craftwerk). OWN SESSION: cold-restart + jseval probe
  bridge=='present' + click a craftwerk:// link + confirm chat.py handler fires.
  Then -> K1.

DECISIONS OWED (K1, carried from 066 - still unanswered):
  - K1 first rung: deterministic dossier (read-only, briefs agent) vs reversible
    flag+drop-from-search tier? (design leans dossier-first)
  - Lifecycle tags (test/ephemeral/session/durable): retrofit existing ~19 findings
    rows (now findings table, migrated) or forward-only?
  - STORE CRUFT real NOW: ~19 findings rows incl. redistill dupes; K1 is the reaper.

START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
  grep -rn "devcenter" src/craftwerk agentkern --include=*.py --include=*.js  # the 5 seam sites + any missed
  grep -rn "registerObject\|channel.objects\|url.scheme()" src/craftwerk       # bridge handshake
  grep -rn "def reconcile\|kind='distillate'\|staleness" agentkern/store_files.py agentkern/store_cleanup.py  # K1
CONCEPTS TO GREP:
  memory.md s4.3 (reconcile primitive - K1 design), s7.1 (K2 pairs with K1);
  context-management.md s6 (removal ops). FOLLOWUP_034 (the seam's sacred history).
CONCEPTS REQUIRED:
  memory.md s4.3 (K1 cannot be built without it). For the seam: none - it's a
  mechanical rename, but READ_FIRST s2.1 (jseval seam) is the HOW.
PATCH-LOG RANGE:
  README_patches blocks 973-987. Next: seam opens fresh (988+).
PRESET (<=4 files):
  src/craftwerk/ui_qt/assets/chat_render.js (bridge+scheme+config),
  src/craftwerk/ui_qt/agent_controller.py (registerObject:1793),
  src/craftwerk/ui_qt/components/chat.py (scheme handler:28),
  docs/concepts/memory.md (K1 s4.3, for after the seam).
DO-NOT:
  - Seam is 5 COUPLED sites - one name-drift = dead bridge, chat blank, jseval-only
    visible. Rename ALL atomically in one patch; verify via cold-restart + jseval
    (bridge present, click a link), NOT bash -n / node --check alone.
  - devcenterConfig (JS-internal) is grep-safe - fold into the same patch, no handshake.
  - docker: `docker build -t craftwerk-sandbox` owed when daemon up (was down).
  - kind='digest'->'overview' is K9, NOT now (only a docstring live).
  - K1 is agentkern -> CROSS-REPO: consumer-grep BOTH trees, contract+replay both hosts.
ACTED ON USER_TODO:
  none (INBOX empty).
