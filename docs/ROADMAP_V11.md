<!-- The active roadmap. The picture + the build frontier. Edited mid-phase by
     merge-patch (READ_FIRST_CLAUDE s10), rewritten only at a version-bump (s10.3).
     grep "^## " for the section map. A roadmap is a CLAIM until verified on disk -
     every session opens by running s11 before trusting any line here. ASCII-only
     by design (V10's em-dash/arrow anchor trap is dead). Companions:
     READ_FIRST_CLAUDE.md (workflow) - concepts/*.md (the deep model, grepped) -
     patches/README_patches.md (per-patch mechanics, grepped) - legacy/ (frozen
     superseded roadmaps + archived inboxes - decision archaeology only). -->

# Dev-Center - ROADMAP V11

**Schema `user_version` 31** (patch282, `chat_turns.path`). **Frontier = agentkern EXTRACTION** (core/ -> standalone `agentkern` pip pkg,
shared by dev-center + rldeck; boundary+contract+first-port DONE, see s8 Phase H).
Prior frontier (superseded): 491 ctx-files
filesystem watcher** (490 re-read batch COMPLETE), on the ENFORCED G1 jail
(411-414). V10 is frozen verbatim at
`docs/legacy/ROADMAP_V10.md`; spent specs live there + in the patch log and are NOT
restated. New in V11: Phase G (Security & Openness), F6-F9 (MCP/plugins, web access,
diagnostics feed, prompt diet), the redaction extension to s0.2, the privacy identity
(s0.4), and a s9 rebuilt with live debt only. External reference scan:
`.dev_center/knowledge/RESEARCH_pi_harness.md` (a KB artifact, not a workflow doc).

---

## 0. THE CONSTITUTION (never superseded)

**0.1 - One principle.** Append-only event log + overlays that change what is
currently active + assembly rules that respect active state. **System-initiated
reduction never mutates or destroys.** Every reduction the SYSTEM performs is an
appended flag the assembler honors: hide -> `status='dropped'`; compact -> a summary
over a seq range, raw turns `in_context=0`; evict -> `in_context=2` + stub; roll up ->
an L2 supersedes L1s; fix a KB note -> a new note supersedes; restore -> re-point to
an earlier seq. Over-fold, the coverage-map bug, eviction, and L2 roll-up all lost
ZERO data - each recovers by flipping a flag. **If a SYSTEM feature seems to need
mutation or deletion, it is designed wrong.** (Full model: `append-only-spine.md`.)

**0.2 - The deletion carve-out (the ONE sanctioned exception) + the redaction
extension (settled 2026-06-10).** Append-only governs the SYSTEM; it does not forbid
a USER from deliberately destroying their own data. L3 `delete_turns` (BUILT 332,
agent path gated by `allow_agent_delete`) removes a WHOLE turn only, and ONLY a seq
not referenced by a surviving pointer (a summary's `supersedes_json`, an
`fs_commit.chat_seq`, a snapshot). Never half a turn; never a referenced seq.
**Redaction of a leaked secret = SUPERSEDE + DELETE:** append a redacted copy of the
turn (placeholder where the secret was) that supersedes the original, then hard-delete
the original row through the existing L3 machinery (user-initiated, eligibility-gated,
logged to `documents kind='delete_log'`). No substring mutation of a stored row, ever;
no second carve-out. **SSD honesty:** DELETE+VACUUM shrinks the DB and clears bloat
(its real job) but does NOT guarantee physical erasure on SSDs (wear-levelling);
never market delete OR scrub as secure-erase. (context-management s6.2-6.3.)

**0.3 - The memory model (the product's spine).** Knowledge is linked long-term
memory (`kb_notes`/`documents` - durable findings about file CONTENT, the L3 digest,
supersession). Context is curated short-term memory (the assembled
`[system][KB index][summaries][raw recent]` prompt - bounded, reconstructed each
turn, every reduction a reversible overlay). **Both are curatable by both parties.**
THE USP: other tools treat context as ephemeral (truncate / silently summarize /
restart); here it is an append-only log where every reduction is reversible and
inspectable. The Token Inspector is the visible PROOF - a competitor whose context
isn't structured this way cannot show "here is every token, reclaim any of it
losslessly." (Full model: `context-management.md`.)

**0.4 - The privacy identity (NEW - the open-source positioning).** Local models mean
nothing leaves the machine (the card cloud harnesses structurally cannot play); the
spine makes every token inspectable (0.3); Phase G extends this to secret-aware
curation (G2) and ephemeral/encrypted projects (G3). "Local + inspectable +
secret-aware + incognito" is the coherent identity no major harness owns
(RESEARCH_pi_harness.md sSecurity). State the honest limits wherever this is
presented: encryption protects at REST only; context is plaintext in the inference
process's RAM; prompt injection from web content has NO solved technical defense
anywhere - we contain blast radius (G1 jail + read-authority browse spans), we do
not eliminate injection; plus the s0.2 SSD note.

---

## 1. THE THREE STREAMS (constitution)

Three independent streams share one `seq` clock; `events.stream` distinguishes them.
Unified timeline = `SELECT ... FROM events ORDER BY seq`. "Revert code only" vs
"restore everything" is always an explicit UI choice, never one button.

| Stream | Records | Source of truth | Undo |
|---|---|---|---|
| `fs` | file changes | git (shadow branch `dev-center/session-<id>`); `fs_commits` = SHA<->spine index | git checkout/revert |
| `chat` | turns | `chat_turns` (SQLite), append-only, linear | drop / fold / evict / (L3) delete |
| `session` | snapshots, pending diffs/tasks, presets, KB notes, skill spans | side tables + spine event types | restore a labeled instant |

Skill spans ride the log as `skill_start`/`skill_end` TYPES on the session stream
(no new spine table; `skill_spans` is the detail). (Full model: `append-only-spine.md`.)

---

## 2. SETTLED DECISIONS (do not revisit - one line each + ref)

- **Persistence:** code branching = git, unlimited; chat branching = NONE,
  linear-with-checkpoints (pi's /tree+/fork is the rejected alternative, seen and
  still rejected). Snapshots = pointers, not copies. Single `session_id="qt_session"`;
  restore = a view ceiling + an appended restore event (B1, 339-355). The STORE is
  the source of truth for the counter, context-files table, and chat render.
- **Token counter = ONE function** (`compute_context_tokens`): server-exact when
  available, else estimate + system_skills baseline. Trigger AND UI label call it. (81/97)
- **Compaction = SEGMENTED append-only** (99): each fold summarizes ONLY its new raw
  turns -> one L1 over that range; summaries never re-summarized. KNOWN-BENIGN, do
  NOT "fix": a GAP after a manual keep-tail fold; ACCRETION until L2 roll-up; an
  OVERLAP from a non-contiguous L2's unioned range. (context-mgmt s5.6)
- **Eviction = OVERLAY** (`in_context=2` + stub), the third axis, not a delete. (100)
- **KB stores FINDINGS (facts about file CONTENT), never VERDICTS.** CAR rating is
  transient session state, never persisted. (context-mgmt s6.4)
- **L2 roll-up = SELECTIVE** (user checkbox OR agent tool, one shared core; 145/146).
  Non-contiguous allowed (benign overlap). L2 bars not rollable (L2->L3 is the
  KB-homed digest, s8-E-B5).
- **Skill = a governed, bracketed span.** EXPLICIT `use_skill`/`end_skill`; the skill
  defines its own stop-condition; NO auto-close heuristics. `write_authority` is a
  HARD gate - ONE gate, two callers. Folder homes only (`<name>/SKILL.md`). Active
  state is spine-authoritative, injected each turn. Skill bodies are acted on ONLY
  inside their span (core.md, 405). (skill-system.md. NB: "WRITE_TOOLS" is a CONCEPT
  name - disk mechanism is `file_tools._jail` + `agent_mode`/`write_authority`.)
- **Skill thinking router** (387/388): frontmatter `thinking: on|off` -> per-request
  enable_thinking + non-thinking sampling preset, restored at end_skill. Fires only
  on use_skill; bare edits still think. VERIFIED live on both skill kinds.
- **Render = thin JS projection behind the `window.*` contract.** PySide correct, no
  TS port; the seam is SACRED. DOM container id == `tool_call_id`. Bounded DOM:
  after a fold, no `in_context=0` node in `#chat`; removals store-resolved via the
  blacklist (`folded_turn_dom_ids` -> `pruneFoldedTurns`, 234/235).
- **Debug = permanent toggleable CHANNEL system** (`core/debug.py`); probes are the
  acute tool; promote long-lived probes to channels. (engineering-lessons s6.3)
- **Context curation:** ONE manifest keystone (`context_manifest()`) feeds BOTH the
  Token Inspector and the agent cleanup skill. Three removal levels: L1 drop / L2
  collect / L3 delete (s0.2-gated). Dedup = ALGORITHM (length+hash); staleness =
  HEURISTIC (soft rank, never a trigger). Two cleanup modes: cheap (metadata) /
  deep-evaluate (load + judge). (context-mgmt s2.4-2.6, s6)
- **Auto-evict policy DEFERRED** - agent-driven + deliberate only (the s9 curation
  ladder is the deliberate path toward it).
- **Plugins = MCP-FIRST (settled 2026-06-10).** Two layers: a thin internal
  PluginAPI for native Python tools (`register(api)`: `api.register_tool`,
  `api.on(event)`, pi's prompt contract - one-line tool snippet + per-tool guideline
  bullets injected only while active, each NAMING its tool) AND an MCP CLIENT for
  everything external (playwright-mcp, github, filesystem - zero bespoke adapters).
  EVERY plugin/MCP tool passes the ONE gate; no second gate, ever. (F6;
  RESEARCH_pi_harness.md.)
- **Web access = blind-DOM, text-first (settled 2026-06-10).** Agent primitives are
  a11y/DOM snapshots + ref-based click/type/navigate (exactly what playwright-mcp
  exposes); screenshots are a human-facing extra; NO dedicated panel in v1. Network
  opens only AFTER the G1 jail; browsing only under a read-authority skill span (the
  gate hard-blocks writes mid-span - our structural edge); domain allowlist on top. (F7)
- **Incognito = EPHEMERAL-FIRST (settled 2026-06-10).** Stage 1: temp store destroyed
  on close, KB/log persistence off. Stage 2 (design-lock later): SQLCipher-encrypted
  projects, password at open. Honest caveats per s0.4. (G3)
- **Secret redaction = supersede + delete** (s0.2 extension) - the constitution
  stays intact; no substring mutation. (G2)
- **Agent may AUTHOR skills, never ENACT them (settled 2026-06-10).** Drafts to
  a loader-inert staging dir; install = human approval (read-only skills too - a
  skill body is stored prompt-injection surface).
- **pending_tasks = machine continuations (settled 2026-06-11)** - surfaced
  per-kind inside the owning feature's UI (skill_install -> Skill store;
  pending_diffs -> B2 diff UI); NEVER a generic panel. User-facing checklist =
  the B6 `tasks` board.
- **Live debug seam (settled 2026-06-10).** run.sh --debug (CDP :9222) +
  tools/jseval.py (READ_FIRST s2.1). Target shape: ONE command dispatcher, N
  clients (terminal pyeval / in-app console / F5 scenarios).
- **core.md stays a THIN core** - situational rule blocks migrate to skills/docs
  read on demand (the pi system-prompt pattern); direction, not a purge. (F9)

---

## 3. CONCEPT LEDGER (the staleness dashboard)

The deep model lives in `concepts/`, grepped on demand. A concept whose last-verified
patch lags HEAD AND whose anchors were touched in the gap is presumptively stale -
grep + check, then bump its header-card stamp (READ_FIRST_CLAUDE s10.2).

| Concept doc | Covers | Last-verified | Drift risk |
|---|---|---|---|
| `append-only-spine.md` | event log, 3 streams, one seq clock, overlay-not-mutation, the carve-out, snapshots | patch356 | **MED** - owes the s0.2 redaction extension (supersede+delete) + V11 ref sweep. |
| `context-management.md` | curated memory, the manifest, fold/evict/drop, 3 removal levels, deletion ethics, dedup-vs-staleness | patch337 | **MED** - owes A2-A5 patch refs 329-337, L2 mechanics 397-401, redaction/secret-hygiene pointers (G2), 'hidden'->'dropped' still pending (accurate). |
| `skill-system.md` | governed spans, write_authority, the one gate, attribution, injection, thinking routing | patch217 | **MED** - owes thinking-router (387/388), 405 span-entry rules, text-edit/
  shell-sed-edit, AND 459 enable/disable overlay + authored_by provenance +
  456-473 store UI. |
| `engineering-lessons.md` | probe-first, one-algorithm, assembled-view-lies, the named traps | patch338 | **HIGH** (+423-444: pre-app QTimer, app-global filter segfault, LayoutRequest paint fence, click-to-engage wheel, READ_FIRST s16) - owes ~7 entries: 383/384 (greedy-sampling loops, self-defeating smoke), 386 (watcher race), 394 (error paths close UI state), 399 (extraction class repeat; invoke-the-keystone), 403b (insert-inside-docstring passes every static check), 404 (an invoke-assert is only as good as the branch it exercises). |

---

## 4. DONE LEDGER

- **567-569 skill-store detail same-selection staleness - COMPLETE (2026-06-13).**
  567 refresh() re-invokes _on_select; 569 manual unload/reload handlers get a
  direct skill-store leg (the 556 run-gate severs the debounce leg off-run).
  Probe 568 pinned the layer, removed after verify.

- **547-563b click-freeze hunt + crash fix - COMPLETE (2026-06-13).** QThread
  keepalive in _StoreScanThread (547, the rapid-restore abort); ctx-files
  incremental in-place sync (549, 775ms->3ms); connect schema-ensure once per
  process (553, ~200ms x6/click); ids-first content laziness (552/554) +
  token_count write-back (560, declared cache column); rows off-GUI-thread
  (555); origin coalescer (551) + debounce span gate (556); fs-watcher churn
  gates (557/559 - settings.json saves rebuilt the tree per click); tail
  early-out (561); tokenizer chokepoint memo (562 - py-spy: 66% of runtime).
  Probes swept (563b). Click chain now ~70ms end-to-end. (built & verified - do NOT rebuild; grep patchNN for mechanics)

- **536-546 eviction pipeline (unload/restore/replay + perf) - COMPLETE
  (2026-06-13).** Real root (prior s9 REREAD diagnosis corrected - calls HAD
  parents): unload/supersede flipped RESULT rows only. 536 tcid reuse on
  supersede; 538 unload = evict_turns + push (greys live); 539 refresh folds
  the PAIR; 540 mutators invalidate _loaded_files_memo; 541 status precedence
  active>evicted>folded + 'evict' col + red x/green restore; 542 replay
  re-grey (evicted_stubs); 543 markToolRestored + push at both restore sites;
  546 bulk disk_deltas (stale loop 650ms->59ms). 537 'evict' channel; 544/545
  probes LIVE (removal owed). tests/test_unload_evict.py (5) = the net.
- **525-533 mid-span live detail + evicted annotation + assembler pair-heal -
  COMPLETE (2026-06-12).** 525: skill panels + inspector join the 502 debounce
  while a span is open (516 data consumed live). 526/527: skill_spans emits
  files_evicted (evicted = ic2 set minus ic1 set - assembler semantics; the
  newest-row first attempt was blind to folded rows); detail row 'N files / M
  evicted' + hover tooltip lists names (528). 528 HEAL: load_active_context
  drops tool_calls without an emitted result - a fold can split call/result
  pairs (25 dangling calls live) = malformed LLM context + forever-'running'
  replay containers; folded_turn_dom_ids already prunes live, so all three
  views now agree. 530: SYMMETRIC heal - orphan tool_results (call folded,
  result left) dropped too; both pairing directions assert clean. Leak-probe 236 REMOVED (inline; sed broke the multi-line
  statement twice - git restore + line-based removal).
- **516-522 mid-run persist + panel refresh + read_file skip + batch render -
  COMPLETE (2026-06-12).** 516: debounce persists service.messages mid-run
  (safe: ast_msg joins messages POST-stream, ai_client 812). 517: missing trio
  legs (evict file-view; REREAD-apply file-view+inspector). 519: panel action
  handlers fallback-only -> RESOLVED the 513 back-to-back 40x anomaly (the
  perceived 500-800ms click delay was the panel's unconditional second
  rebuild). 520: read_file [UNCHANGED] stub via store_files.disk_delta (ONE
  algorithm, three consumers) + force arg (description hardened - the model
  grabbed it on attempt 1). 521/522: batch-header menu z-trap
  (.batch-header.menu-host z:10) + caret -> CSS ::before (innerText on a
  menu-bearing header baked opacity:0 menu labels into stacked rows).
- **509-514 unload-delay hunt - COMPLETE (2026-06-12).** Remove-click 476ms
  -> ~25ms. THREE stacked causes, probe-pinned in order: (511) N+1 sqlite
  connect+query+disk-read per row in _disk_delta -> bulk
  newest_incontext_contents + (event_id,mtime,size) stat-cache; (512)
  patch367 re-tokenized EVERY tool_result on each memo miss -> module
  _tok_memo {event_id: tokens}, never invalidates (append-only immutability
  IS the cache proof); (514) all 5 panel action handlers double-refreshed
  after the controller trio (the 899ms tail) -> fallback-only. LESSON: tag
  the refresh ORIGIN before optimizing the work.
- **495-507 refresh-audit -> live panels + 503 cascade - COMPLETE (2026-06-12).**
  Refresh buttons dead (ctx-files/skill-log/skill-store/snapshots; inspector
  kept); 6 inspector feed hooks incl. snapshot-restore (refreshed NOTHING);
  inspector 3-col (restore col out), tags out, folded-dim + legend; skill-store
  [active] marker (HTML-delegate reuse) + span meta row + [enabled]/[disabled]
  badge rename; per-tool router refresh (span edges live, 300ms debounce);
  closeEvent scan-thread wait. ATTRIBUTION FIXED: store_skills _json194 never
  imported (dead ~300 patches), files = reads UNION writes; skill_panel
  setItemWidget-detached UB segfault (504) + missing Path (506) unmasked by the
  now-populated spans. tests/test_skill_spans.py = synthetic-span net.

Phase-level compression; mechanics in the patch log, models in `concepts/`. Deeper
history: the V10 freeze.

- **491-493 fs watchers + ctx-files sort/menu - COMPLETE (2026-06-11).**
  Controller-owned watchers (lazy, 300ms debounce, replace-on-save re-add):
  491 ctx-files (watch set follows rows; stale color live), 493 skills
  (project+pending dirs+SKILL.md -> store/panel auto-refresh + System Log
  note; shipped skills unwatched BY DESIGN). 492: sort key = DISPLAYED name,
  numeric cols first-click desc, stale GLYPH off (code kept, color-blind
  mode later), re-read col hideable, one-shot fit/stretch col-menu.
- **490 ctx-files re-read batch - COMPLETE (2026-06-11).** PROBE488 removed;
  ONE _disk_delta (unchanged-skip + stale indicator, computed never stored);
  reread_stale_files + panel re-read-all (stale rows only); amber glyph +
  header stale legend; stage/fold warnings -> System Log; session_start 451
  assert fixed (string id). VERDICT: glyph only useful with a live watcher.
- **theme.py + ctx-files tree rebuild + stage NameError fix - COMPLETE
  (484-489, 2026-06-11).** ui_qt/shared/theme.py (consts, QSS templates,
  sort_label glyphs, link_button w/ button_style hook) + headless test;
  active_files.py rebuilt as QTreeWidget (probe-validated 18px rows, sections
  = parent items, dedicated titled re-read/remove columns, all 470-473
  persistence kept); ROOT-CAUSE: stage_or_load_file called save_turns
  undefined in store_files since the store decomposition (399 class,
  swallowed by logging.warning) - every panel stage/re-read wrote NOTHING;
  lazy-import fix, invoke-verified.
- **Skill-log grouping + header-sort convention + store detail - COMPLETE
  (477-483b, 2026-06-11).** Log: one container per skill name, active pinned,
  spans as children, per-group collapse + sort col/dir persisted; CONVENTION:
  sort = clickable column headers, 467 text-glyph arrows (native indicator
  invisible under custom ::section QSS). Store: header sort BAR
  (skill/authority/source text buttons, header hidden); detail pane redesigned
  (badges, hairlines, stacked meta grid, span-usage row). Ctx-files: copy btn
  out, border + left headers. Diagnosis logged: QTableWidget cellWidget row
  floor -> QTreeWidget rebuild (s9 theming).
- **Skill-store UX + context-files redesign - COMPLETE (458-473, 2026-06-11).**
  Master-detail store (splitter, painted lock/LED icons, sort buttons, per-skill
  actions incl. Start/Explain via input-box send); skills enable/disable =
  agent.json overlay (discover filters; folder untouched); authored_by stamped
  at install; delete_skill HUMAN-ONLY (system locked); Workshop order CF-TI-
  Store-RA|SL; global dark scrollbar QSS; ctx-files: gridless, 20px Fixed rows,
  optional-column menu, collapsible Active/Folded sections, Python-side sort
  (Qt sort scrambles spans). ALL new UI state persisted (READ_FIRST s16 rule).
- **F10 skill store v1 + Workshop splitters - COMPLETE (454-456b, 2026-06-11).**
  QSplitter rows + beside= nesting + persisted sizes; SkillStorePanel (pending
  installs approval UI -> install_pending_skill; Discard = status flip only) +
  browse; list_pending_tasks; dock renamed 'pending approvals'; headless test.
- **G2-6 propose_skill - COMPLETE (451, 2026-06-11).** is_policy_bearing
  carve-out for .dev_center/pending_skills/ (jail still applies; bash writes
  stay token-blocked - deliberate); store_db pending_tasks primitives;
  ProposeSkillTool (WRITE_TOOL, kind='skill_install');
  skills.install_pending_skill HUMAN-ONLY; 4 headless tests.
- **G2-2..5 secret hygiene core - COMPLETE (446-449, 2026-06-11).** secret_scan
  PURE core (regex+entropy, [REDACTED:<sha1-8>]) hooked at the ONE gate (read/
  bash output incl. errors) + log tail; scrub_secret = supersede+delete on the
  SAME event_id (events row never moves) + delete_log + VACUUM; protect_paths
  one-way tool (no removal tool by design, NOT a WRITE_TOOL); protect-scan
  skill (read-authority, leans on boundary redaction). 12 headless tests.
- **G2-1 deny-list - COMPLETE (423/424, 2026-06-10).** check_read +
  load_ignore_patterns (gitignore-LITE, NO negation by design) in
  sandbox_policy; READ_TOOLS through the ONE gate + in-walk search filter;
  .dev_center/ignore seeded; tests/test_sandbox_policy.py (headless, 6).
- **Server-log follow + settings UX sprint - COMPLETE (425-444, 2026-06-10).**
  --log-file launch injection + offset tail via log_emitted + source
  indicator (ONE tail_source_state); wheel guard v2 click-to-engage;
  settings collapse persistence (3 mechanisms, one settings_collapsed dict);
  ghost root-caused: POSTED LayoutRequest paint fence (singleShot-0 re-enable).
- **G1 sandbox jail - COMPLETE (411-414, 2026-06-10).** Pure
  `core/sandbox_policy.py` (policy-bearing deny class: every SKILL.md,
  .dev_center/{skills,ignore,agent.json} > jail allow > default deny + bash
  inspection) wired into ToolRegistry.execute (the ONE gate, extended);
  sandbox_jail default ON; jail_roots via agent.json (this repo:
  test_agent+.dev_center); SimpleProjectContext root coercion (414, fails
  CLOSED on garbage root); adversarial poke blocked live; docs/help/security.md.
- **Per-turn copy + menu hover system - COMPLETE (415-420e, 2026-06-10).**
  Copy / Copy turn (user msg -> next user msg) / remembered Visible-All mode on
  ALL bubbles+containers; ONE walker (blockToText) on LIVE elements; batch
  header+tools halves handled; hover-opens unpinned, click pins (tinted),
  leave-closes, menu-host z-chain lift. SCARS: detached-clone innerText,
  anonymous wrappers, top-level batch-container split, QWebEngine clipboard
  resolves-but-never-lands.
- **Live debug seam - COMPLETE (416/417/421, 2026-06-10).** run.sh --debug,
  tools/jseval.py (#chat autodetect across the app's multiple web views),
  window._copy415 test seam, READ_FIRST s2.1.
- **Hygiene/agent-discipline sweep - COMPLETE (403-406, 2026-06-10).**
  store_compaction<->session_store back-edge DEAD (403: `_message_from_row` +
  `_serialize_tool_calls` lifted to store_db; 403b: the lifted `import json as _json`
  had landed INSIDE store_db's docstring - text, not code - passing ast/grep/smoke;
  real import added, all codec branches invoke-verified, manifest reconciles 28/7167).
  session_start.sh now INVOKES rollup_summaries per session (404: stubbed LLM, tmp DB
  copy, timeout-wrapped). core.md refined (405: skills entered ONLY via use_skill
  spans; rule-4 intent carve-out - if the requested state already holds or the target
  is ambiguous, ask, never guess a write; one closing reply per task incl. after
  end_skill; write_authority legend). agent_instructions.md rewritten (406:
  agent_service not the architect ghost, real tests/, skills index, interim WRITE
  GUARDRAIL: test_agent/ + .dev_center/ only - superseded by G1 when built).
- **387/383 retest - CLOSED (live trace 2026-06-10).** Thinking router verified: zero
  thinking inside both skill spans (shell-sed-edit, text-edit); echo-trust held all
  session (zero post-edit re-reads); sed recipe followed exactly. Residuals filed:
  post-end_skill double-confirm (fixed by 405), ambiguity-guess (fixed by 405),
  bounded bare-edit churn (acceptable post-384).
- **Compaction-bar UX + L2 rollup root-cause - COMPLETE (392-401).** The live L2
  failure was a missing `import json as _json` in store_compaction (399, found by
  headless probe with stubbed LLM). Bar always closes (394); level styling at birth +
  real summary_tokens (397); live ticker (400); button sum (398); L2 born IN PLACE,
  superseded L1 bars removed live (401); braille/decimal chrome (392/393/395/396).
  PRIORITY ZERO persistence CONFIRMED CLOSED (turns survived relaunch).
- **Live in-editor diff animation - COMPLETE (357-361c, 374-381, 386).** Word-level
  per-region typewriter (379, back-to-front, reentrancy-guarded); external changes
  animate via QFileSystemWatcher + buffer diff (380/381); the mangle race fixed
  (386: coalesced debounce, echo suppression, cancel-before-reload, live_diff_cap).
  apply_patch/write_file do NOT animate -> s9. SCARS: tuple-in-details crashes
  save_turns; .tpl edits invisible until Download-Monaco rebuild.
- **Snapshots (Phase E B1) - COMPLETE (339-355).** Backend create/list/get/restore
  (restore = `restore:<snap_id>` session event; assembler resolves the ceiling -
  one algorithm, all read sites inherit); stash-first checkout (341), never --hard;
  panel via WorkshopPanel + suppressible confirm() + help/Library system (349-355);
  SnapshotListTool = agent read, NOT a WRITE_TOOL.
- **Agent loop discipline (383/384).** Qwen-spec sampling (the re-read/1min loop was
  near-greedy thinking churn, not prompts); edit-state ground-truth contract +
  changed-region echo; shell-sed-edit skill. Skill thinking router (387/388) +
  path-conventions dedup + text-edit skill.
- **Phase A - context curation - COMPLETE (237-272, 329-337).** Manifest keystone
  (delta 0 vs assembler) - Token Inspector (delta 0 vs counter; Python-side sort) -
  drop/collect/delete primitives - skill-body whole-turn dedup - context-cleanup
  agent skill + gated agent-delete - inspector render bug fixed (335/336, the
  verbatim-extraction call-resolution class) + s11 invoke-assert guard (337).
- **Phase D - structural decomposition - COMPLETE (308-321).** git_tools isolated
  (308); threads/replay/bridge extracted (309-311); file_tree_state pure math +
  checked-set source of truth, settle race killed (312-319); coupling goal, not
  line-count. D4 theming DEFERRED.
- **Store decomposition - COMPLETE (322-329).** 5 family modules behind shims;
  store_db base extracted (329) killed the store_* bottom-import cycle; 403 killed
  the LAST back-edge (store_compaction).
- **A.5 freezes - RESOLVED (290-307)** via `_StoreScanThread` off-threading.
- **Foundations:** spine + chat persistence + replay (27-46); commit-on-edit repair
  (134/134b); counter unified (81/97); segmented compaction (35-99); eviction +
  knowledge loop (100-108); L2 roll-up (145-148); read-stacking dedup (167-188);
  skill pillar COMPLETE (189-217); debug channels (204-214); hide/restore + OOM fix
  (218-235); store/replay perf, `chat_turns.path` schema 31 (282/283/285);
  preset-deselect checked-set fix (338); explorer/presets/UX (109-168);
  legacy/rename/identity (132-157).
- **pi harness scan (2026-06-10).** KB artifact `.dev_center/knowledge/
  RESEARCH_pi_harness.md` (architecture, ~25-event extension bus, 25-line system
  prompt anatomy, security patterns, capability comparison, MIT). Actionables are
  F6-F9 + G1-G4 + the s9 adapter enrichment - the roadmap, not the KB, is the
  workflow home.

---

## 5. SCHEMA REFERENCE (user_version 31)

```
events(id PK, ts, seq INTEGER UNIQUE, stream, type, session_id)
   -- type includes skill_start / skill_end on the SESSION stream (no new table)
seq_counter(id=0, value)
sessions(id, started_at, summary)
fs_commits(event_id, sha, branch, file_path, original, patch, tool, reverted, chat_seq)
chat_turns(event_id, role, content, thinking, tool_calls_json, details,
           status DEFAULT 'active',      -- active | dropped (disk literal: 'hidden')  [user axis]
           pinned INT DEFAULT 0, token_count INT,   -- token_count NULL on disk; manifest computes live
           in_context INT DEFAULT 1,     -- 1 active | 0 folded | 2 evicted  [compaction axis]
           evict_stub TEXT,
           path TEXT)                    -- patch282 (schema 30->31): indexed loaded_files
summaries(event_id, stream, level, covers_from_seq, covers_to_seq, body,
          supersedes_json, in_context INT DEFAULT 1)   -- L1 home; L2 supersession substrate
kb_notes(event_id, title, body, source_from_seq, source_to_seq,
         relates_to_paths, tags, status DEFAULT 'active', supersedes, skill TEXT)
skill_spans(event_id PK, name, write_authority, relative_path)
snapshots(event_id PK, name, created_by, chat_until_seq, fs_sha, manifest_json)   -- B1 BUILT
pending_diffs(event_id, file_path, original, proposed, tool, status DEFAULT 'deferred') -- B2
pending_tasks(event_id, kind, payload_json, status DEFAULT 'pending')          -- continuations
documents(event_id, kind, path, body)              -- B5 L3 digest + delete_log (332)
search_index USING fts5(event_id, kind, title, body)                           -- B3 (unwired)
-- tasks(...) : s8 Phase E-B6 (intent/goals; NOT pending_tasks):
--   event_id PK, title, body, kind(bug|feature|refactor|debt|chore),
--   milestone, preset_path, relates_to_paths, kb_refs,
--   status(open|active|blocked|done|dropped), source_from_seq, source_to_seq
```

**Two-lifetime rule:** `pending_tasks` = runtime CONTINUATIONS (~one session);
`tasks` = INTENT/goals (milestone-linked, span weeks). The Workshop board is a VIEW
over `tasks`.

Config: `app_config['debug_channels']`; `.dev_center/agent.json` per-project agent
name; logs `.dev_center/logs/debug/`; inspector state `token_inspector_*`;
`allow_agent_delete` (333). G-phase additions land here as they ship
(`.dev_center/ignore` deny-list, incognito flag, allowlist).

---

## 6. ENGINEERING LESSONS (pointer)

The discipline - probe-first, one-algorithm-not-one-call-site, the assembled-view
lies, the named traps - is distilled in `concepts/engineering-lessons.md` and
enforced in `READ_FIRST_CLAUDE` (s4, s4a, s6, s7). This roadmap does not restate it.

---

## 7. INVARIANTS - must not regress (read before any structural move)

- The **append-only event spine** (monotonic seq, overlays not mutation; s0.1). User
  deletion the only carve-out; redaction = supersede + delete (s0.2).
- The **strict JS/Python boundary** (`window.*` + QWebChannel; web view a dumb
  projection).
- **Thread-safety** (QThread + queued Signals: `_StoreScanThread`, `_TokenCountThread`,
  `_L2RollupThread`, `_IdleCompactionThread`, `ReviewBridge`) - validate with
  `test_agent_review.py` before AND after any move.
- The **single token-counter source of truth**; the components/shared decomposition.
- The **one skill/agent gate** - never a second gate. G1's interceptor EXTENDS this
  gate; F6 plugin/MCP tools route THROUGH it. One enforcement point, N callers.
- The **debug-channel chokepoint** (`debug.log`) - no raw global_logs creep.
- The **bounded-DOM invariant** - after a fold, no `in_context=0` node in `#chat`.
- The **manifest reconciles** - Inspector total == chat counter (delta 0); manifest ==
  assembler (delta 0). Any new cleanup/redaction op preserves both.
- The **store_* base-module dependency** - siblings import spine primitives FROM
  `store_db`; never re-export-cycle back (329 + 403; s11 asserts both edges dead).
- **Secrets never enter the spine post-G2** - redaction happens at the tool boundary,
  BEFORE persistence; scrub is the remedial path, not the design.

---

## 8. BUILD ORDER - THE FRONTIER (detail grows here)

*Rule: build everything whose foundations are present; defer what depends on absent
systems. Each patch anchor-validated, dry-run first, ONE heredoc. Confirm the
mechanism on disk before trusting any claim. COMMIT between batches.*

### Phase H - AGENTKERN EXTRACTION (the live frontier, 2026-06-24)

Extract the agentic core into a standalone pip package both dev-center (Qt host)
and rldeck (FastAPI host) depend on - ends the two-fork divergence. Plan of record:
`docs/AGENTCORE_EXTRACTION.md` (DISK-VERIFIED API surface, event-bus seam, bidirectional
merge manifest). Reverse-flow manifest: `docs/RLDECK_LEARNINGS_FOR_DEVCENTER.md`.

- **PyPI name = `agentkern`** (RESERVED, https://pypi.org/project/agentkern/). Chosen after
  agentcore/corespine/agentkernel/agentbase were all taken (genre namespace being strip-mined).
  Engine name is CLOSED - do not rename. `agentpit` reserved as a separate PRODUCT-name
  candidate (decide at launch; zero code impact).
- **H1 boundary - DONE (572/573):** src/dev_center/core -> repo-root agentkern/; 50
  consumers + 18 in-core self-imports rewritten; agentkern/pyproject.toml; `pip install -e
  ./agentkern` into dev-center's env. App runs unchanged. (Rename 576: agentcore->agentkern.)
- **H2 host contract - DONE (575):** the event bus (AgentLoop.subscribe/emit, typed
  AgentEvent) ALREADY existed and the Qt host already subscribes (agent_thread); step 2
  DECLARED the public surface in agentkern/__init__ (__all__ + contract doc, no eager imports).
  ZERO write-path leaks: every ui_qt mutation already routes through the one gate.
- **H3 bidirectional merge - IN PROGRESS (the hard part).** Fold rldeck's context-hygiene
  advances into agentkern (reconciling dict+run_id shapes to agentkern dataclasses):
  - dup-cleanup action - DONE (577): CleanupDuplicatesTool. FIRST port; proves the premise.
  - ephemeral introspection sweep + turn-end size cap (RLDECK_LEARNINGS s1) - NEXT; each
    touches ai_client.AgentLoop append path -> own patch, NOT stacked.
  - keep-from LLM resolver (s2); hard-budget surfacing/get_context_status (s3) - later.
- **H4 rldeck adopts agentkern.** Swap rldeck's forked core for the package; keep rldeck's
  host layer. rldeck Phase 4 becomes "adopt the registry," not "port files." (Cross-repo:
  agentkern source lives in dev-center's tree; cannot anchor-patch rldeck from here.)
- **Phase B (repo split) - DEFERRED** until the API stops moving: `git filter-repo`
  agentkern/ to its own repo, then `pip install` from a real index. Name already settled.

### Phase G - Security & Openness (NEW; the frontier)


**G2 - Secret hygiene - COMPLETE (446-451).** Residue:
1. **Deny-list: BUILT (423/424)** - see s4. Negation deliberately unsupported.
2. -5. **BUILT (446-449)** - see s4 DONE. Spent specs deleted (s10.3).
6. **BUILT (451)** - see s4 DONE. F10 owns the approval UI (now frontier).

**G3 - Incognito projects (ephemeral-first).**
- **Stage 1 - ephemeral:** a project-open flag -> `db_path()` returns a tempdir
  store destroyed on close; KB writes disabled; transcript-bearing session events
  not shadow-committed; debug channels + server log-tail suppressed. Visible
  incognito indicator in the UI (the Firefox lesson: the user must SEE the mode).
- **Stage 2 - encrypted (DESIGN-LOCK LATER):** SQLCipher store + KB, password at
  open, key never persisted. Open questions for the design pass: pysqlcipher
  packaging, forgot-password = data loss (by design - say so), migration of an
  existing project into encrypted form. Honest caveats per s0.4 everywhere this
  surfaces.

**G4 - Open-source prep.**
- License: **PARKED** (MIT = simplest, matches pi; Apache-2.0 = patent grant).
  Decide before first public push.
- Repo-history secret audit: `.dev_center/`, logs, test DBs verifiably absent from
  EVERY commit (not just gitignored now); `git filter-repo` if not.
- CI: headless pytest (`QT_QPA_PLATFORM=offscreen`) + ruff on PRs.
- CONTRIBUTING.md + SECURITY.md; portability pass (Win/macOS paths, the pkexec/
  systemctl Linux-isms in settings.py - see s9 infra-in-UI).
- Supply-chain checklist for third-party plugins when F6 ships (pi reference:
  exact pins, lockfile ground truth, --ignore-scripts installs, audit in CI).

### Phase E - Track B persistence (remainder; foundations built)

**B2** - Diff deferral + pending-task persistence (`pending_diffs`/`pending_tasks`
exist).
**B3** - Project Hub / Activity panel (one `events` source; lenses = SQL WHERE; FTS5
search; DB-backup slot).
**B4** - Undo stack + agent tools (git-native pickaxe).
**B5** - KB evolution + **L3 digest** home + injection (`documents kind='digest'` or
pinned kb_note, injected at session start into `[KB index]`; update = ONE LLM call
over current-L3 + L2s-since -> new L3 SUPERSEDES old. TRAP: L3 is a FINDING about
the PROJECT, never a transcript digest). Session metrics = manifest aggregations,
ZERO new per-eviction storage. Eviction finding-pointer link lands here
(context-mgmt s7.2).
**B6** - Workflow engine + End Session + `tasks` table + todo board + L3 update +
multi-level assembly (greedy fill across levels at build time).
**B7** - Synthesis / roadmap generator (`core/corpus.py`; can regenerate this file).

### Phase C - Core backend & context tools (opportunistic)

- **UNDO-ROLLUP** `undo_rollup(l2_event_id)`: flip the L2's L1s back `in_context=1`,
  L2 `in_context=0`. UI on the L2 bar. Pairs with A3-pin.
- **A3-pin** - wire "restore to context" to `pinned` -> assembly emits the range raw.
- **Compaction-bar tokens (REAL build - `tokens_folded` does NOT exist).** Sum
  `token_count` over the folded range AT FOLD TIME, persist into summary details,
  read in BOTH controller payload sites (replay must NOT query per-bar - the 54a
  flood guard), render `Total: 26k -> 543 tok`. (USER_TODO #36/#37 spec.)
- **Agent roll-up automation POLICY** (tools exist, 146): disposable bugfix segments
  yes; precious early segments no.
- **Semantic compaction V1.** LLM picks the cut from a cheap turn manifest - still
  ONE contiguous fold. SAME manifest shape - reconcile with `context_manifest()`
  (likely one parameterized manifest) BEFORE the second consumer.
- **Guarded compaction-delete + backup LOAD** (backups exist; no load fn).
- Batch apply/discard diffs; recently-modified tab (50 latest, #33); Workshop
  QSplitter BUILT (454: vertical rows + beside= horizontal nesting, thin
  hover handles, persisted sizes, activity row moved last, dock renamed
  'pending approvals'); settings soft/hard limits panel (+ est. tokens for max_read_char, #38);
  editor file-header token counter (#8); per-file token export.

### Phase B - Chat-render & panel polish (renderer stable)

- **Modifier-key selection model** (shift+click = message; dbl-click+shift =
  turn; ctrl additive; alt includes containers; copy-cursor while held). Prereq:
  per-container stable IDs. (User spec 2026-06-10.)
- **Per-container stable IDs (own session)** - blocks L2 collapsed-container,
  all-container menus, container copy. `#chat` is FLAT; containers lack stable ids
  (the 233 failure is the evidence). Own fresh session, do NOT tail-splice.
- **Naming debt: `hidden` -> `dropped`.** Sweep JS + SQL + notes.
- Row-snap scrolling (#40); explorer token-export.

### Phase F - Product direction (design-lock unless marked)

1. **Chat mode + personalities -> TUTORIAL mode.** A `chat` agent mode with
   selectable personalities, managed LIKE skills (.md + frontmatter) but a SEPARATE
   registry, NO write_authority. Needs a design pass. (skill-system s7.2)
2. **Codebase interdependency made visible.** An ast-derived import/call GRAPH as a
   `documents` artifact, rendered + injected like the L3 digest - a GRAPH (exact,
   symbolic), not a vector problem (aider's repo-map is the prior art, done
   symbolically). Symbolic-vs-vector design pass first. (#9)
3. **Agent retrieval discipline.** A grep/line-range skill (read only the matching
   span); same read->extract->drop pattern as the cleanup skill. (#41/#46)
4. **Onboarding hard-reset.** Re-run ALL onboarding phases fresh on an existing
   project. (#6)
5. **Scenario / demo engine (capstone - needs B1 + F1).** Loadable scenarios (a
   faulty chat the cleanup skill restores; buggy code the agent debugs), scripted
   start-message, polling tool, dedicated start/end. A scenario IS a B1 snapshot;
   it rides F1 personalities. (#48)
6. **Plugin surface - MCP-first (settled, s2).** (a) Internal PluginAPI:
   `.dev_center/plugins/<name>/plugin.py` exposing `register(api)` -
   `api.register_tool` / `api.on(event)` + the prompt contract (snippet + named
   guideline bullets while active). (b) MCP CLIENT: discovery/config of servers,
   tool import, every tool through the ONE gate. Hot-reload story = the s9
   os.execv item (now a co-requisite). Prereq: G1.
7. **Web access via playwright-mcp (settled, s2).** Rung 1 today: a `web-test`
   skill driving playwright through execute_bash (zero new code, post-jail). Rung
   2: playwright-mcp through F6 - a11y snapshot + ref click/type/navigate;
   screenshots human-facing only; no panel v1. Security ladder per s2/s0.4:
   jail -> read-authority browse span -> allowlist.
8. **Post-edit diagnostics feed.** After a successful edit, run ruff (configured,
   report-only) on the touched file; append a one-line diagnostics summary to the
   tool-result echo. The cheap half of the LSP loop; pairs with verify-run (s9
   harness ladder). LSP-proper later.
9. **Prompt diet (direction, not a purge).** Migrate situational core.md blocks
   (unified-diff format, sandbox detail, KB conventions) into skills/docs read on
   demand; keep the always-paid core thin (pi: ~25 lines + pointers). Measure:
   system+skills baseline tokens before/after each migration.
10. **Skill store panel - BUILT (456; see s4).** v2 ideas only: COPY-ON-WRITE
    'edit a copy' (settled 2026-06-11): shipped skills are READ-ONLY (app dir,
    clobbered on update); Edit on a shipped skill copies the folder to
    <project>/.dev_center/skills/<name>/ and opens the editor - the existing
    discover_skills name-override does the rest; store badge 'overrides
    shipped'; delete project copy = revert to shipped. Skills fs-watcher BUILT
    493; skill CATEGORIES/TAGS spec: a frontmatter field (like thinking:),
    store group/filter via the existing sort-bar machinery, prompt catalog
    grouping later; NAMING Q OPEN: single category vs tags list (tags age
    better for F6 third-party skills). 493 watcher detail: (project+pending
    dirs + SKILL.md files -> auto-refresh + System Log
    note; disk edits are NOT spine events, so NOT recent-activity - B3 shows
    propose/install natively). A Workshop
    section LEFT of the skill log (splitters BUILT 454). Two sections:
    PENDING INSTALLS (rows over pending_tasks kind='skill_install'; Install
    button = the human approval -> skills.install_pending_skill; Discard =
    status flip ONLY, staged folder stays - rm is human) and INSTALLED
    (discover_skills browse, read-only v1 - NO activate toggle: skills are
    spans, not switches). Plus list_pending_tasks SELECT helper in store_db +
    controller read method + headless pytest. v1 local-only (third-party = F6).
- *(parked)* Expose dev-center itself AS an MCP server (spine/manifest/KB as tools
  for external agents) - revisit after F6.

### Verify-first (re-confirm if touched)
Token counter label==trigger; no auto-compact below ~49k; batch ceiling ~24k; render
markdown/bridge/replay/tool-calls; commit-on-edit lands SHAs (spot-check each
session); skill spans pair cleanly; debug channels toggle; active-skill line
injects; after `compact_now`, `#chat` holds no `in_context=0` node.

---

## 9. LOOSE ENDS (live debt only; done items pruned at the V11 cut)

**AGENTKERN (Phase H) debt:**
- engine source now lives in repo-root `agentkern/` (NOT src/dev_center/core) - `-e`
  installed; reinstall after any move or import fails (run.py only puts src/ on path).
- H3 ports owed: ephemeral sweep + turn-end size cap (own patches, loop append path);
  keep-from resolver; hard-budget surfacing. Read rldeck source (patches 126/136/086/087)
  before each - port from source, not from the spec.
- AGENTCORE_EXTRACTION.md + RLDECK_LEARNINGS_FOR_DEVCENTER.md still say "agentcore" in
  prose - rename to agentkern on next doc touch (cosmetic; not code).
- agentpit (product name) reserved 0.0.0; optional 0.0.1 with description.

(skill-store mid-span refresh BUILT 525; inspector joined the debounce -
its refresh-button retirement joins the panel-by-panel audit below.)
**GUI-thread fan-out pattern (NAMED 547-563 hunt):** every store write fans
out to every panel; remaining sync offenders, each its own small patch:
config.save 150-217ms per UI-state change (debounce writes); status
._check_all ~91ms sync remnant (infra-in-UI extraction); discover_skills
full re-parse per debounce fire (cache per watcher generation); double
refresh pass per click (click + debounce, cheap now, dedupe later).
**py-spy seam:** setcap cap_sys_ptrace on py-spy = agent-usable profiling
(perf-debug skill rung 3); decide whether to bake into setup docs.
**Leftover 544 timing-init lines** (_t544/_e0544, unused) - sweep on next
touch of unload/restore handlers.
**Fold-boundary call/result atomicity (prevention):** the fold cut can split
an assistant tool-call turn from its results (528 heals at assembly; the cut
itself should treat the pair as atomic). Fix in the fold-range selection.
**ctx-files evicted-row jump-link:** evicted file rows link/scroll to their
greyed chat container (id == tool_call_id; scrollIntoView push) - pairs with
the chat-render eviction badge item (settled 2026-06-12).
**ctx-files optional 'skill' column:** span attribution per file while a span
is open, via the existing optional-column menu (468 machinery) - the panel
home for 'which files belong to the active span' (settled 2026-06-12).
**Copy-menu All/Visible mode not persisted (s16 violation):** JS-only state;
needs JS->bridge->app_config round-trip + restore at render init. Own patch
(crosses the seam).
**Thinking-header innerText sites (625/628/1049/1053):** fixed-string so no
stacking, but an innerText write would nuke a menu child if .think ever hosts
one - convert to the 522 ::before pattern on next touch.
**Sticky-collapse compositor ghost:** batch collapse can paint the sticky
header twice for a frame (DOM clean, jseval-verified); cosmetic, 442 family.
**force-arg watch (520):** if the model keeps passing force=true despite the
hardened description, drop force from the schema (config/human-only re-read).
(mid-run persistence BUILT 516 - see s4 DONE.)
**ctx-files panel incremental rebuild (FRONTIER - probes live):** panel
refresh ~790ms = full tree rebuild (43 rows x setItemWidget) on every
refresh; ROWS read is 59ms post-546. Fix = diff rows, update in place.
**Crash hunt: QThread destroyed-while-running on rapid restores (core dump).**
_tok_threads + _insp_threads ARE list-guarded - suspect another thread
(panel _StoreScanThread? close path). Reproduce under faulthandler.
**Restore semantics:** reload_file_manual targets ALL historical copies
(147 for one file, ic 0+2 by design) - decide newest-only vs all; check the
counter after a wide restore (context balloon risk).
**Probe removal sweep:** 544/545 probes + [ROWS]/[REFRESH] lines out once the
rebuild fix lands; 537 'evict' channel STAYS (registered channel).
**Skill-store gap audit (user req 2026-06-12):** compare installed/planned
skills vs the discipline in READ_FIRST + roadmap s9 agent ladder (code-debug =
the probe-first bug-pinning behavior, verify-run = the run-and-parse loop);
deliverable = which behaviors exist, which are missing, in what order to author
them. NOTE: the agent lacks a wrap-and-measure timing-probe primitive entirely.
(513 40x anomaly RESOLVED 519: it was the panel handlers' unconditional
second rebuild after the controller trio; handlers now fallback-only.)
**495-507 residue:** inspector join the 502 debounce + retire its refresh
button; empty-shell spans (model batches use+end_skill - core.md nudge?);
thinking-rule segment empty even in-span; detail span row only for OPEN spans
(show last closed span too?); 503-class sweep: grep remaining except:pass
around json/Path in core (consumer-audit lesson).

**G2-6 follow-ups (451):** install_pending_skill bridge/CLI surface (F10
button home); session_start.sh owes 451 asserts (carve-out + tool present);
discard-pending-skill is human-side rm (no tool by design).
**G2 follow-ups (446-449):**
- context_manifest 'redacted' flag (details json carries it; surface in rows).
- Token Inspector scrub UI (the natural face: every token -> scrub these).
- settings toggle for options.secret_redaction (per-project off-switch, no UI).
- Agent test-drive ritual: snapshot-CREATE agent tool (restore stays human) +
  spine-injected '## SNAPSHOT' line (mirror ACTIVE SKILL injection) so the
  agent knows a rollback point exists before testing; pairs with verify-run.

**Agent / harness ladder (priority order: G1 jail is #1 and lives in s8):**
- **verify-run skill** (thinking: on) - run smoke/pytest via execute_bash, parse
  failures tight (test + assert + 3-line tail), loop edit->run->fix; stop on green
  or a reported finding. THE quality edge vs codex/Claude Code. After G1.
- **Agent-eval cluster:** (a) regression harness - 3-5 canned headless tasks vs the
  live model asserting TRACE SHAPE (thinking tokens < N, no re-read after own edit,
  right tool, no write_file for fragments); the 387-retest trace is test case #1;
  spine sessions are native replay data. (b) no-think heuristic for skill-less
  short edit turns - only if needed post-405. (c) `trace` debug channel (per-turn
  thinking tokens, tool sequence, re-read count).
- **git-ops skill** (shell, thinking: off) - diff review, staged commit, revert
  THROUGH the spine machinery; never raw destructive git.
- **code-debug skill** (thinking: on) - the probe-first ladder for the embedded
  agent; deliverable = a FINDING.
- **Curation policy ladder** - WHEN does the agent curate unprompted: threshold ->
  SUGGEST cleanup -> confirm -> later autonomous exact-dup drops only. The
  deliberate path toward the deferred auto-evict (s2).

**Context / compaction:**
- (unload desync FIXED 517/519: missing trio legs + double-refresh.)
- Token-Inspector polish cluster (one patch-set + one bridge patch): role sub-groups
  with sums; grey-state -> tooltip (3 states share grey); active-row numbers white;
  folded full_tokens muted "(312)"; double-click jump-to-seq (bars via data-from;
  active turns via data-turn-id; folded -> covering bar).
- Compaction nav + policy cluster: inline "Compacting N turns -> jump" line;
  auto-jump setting; in-place birth for L1/agent rollups (401 covers the button
  path only); AUTO-L2 trigger over a token threshold (ACCRETION hit 29 bars live) -
  gate via the curation ladder, suggest-then-confirm first.
- Replayed compaction bars: data-tokens + DOM ids (else 398 sum partial, 401
  in-place falls back after restart).
- L1<->L1 summary overlaps observed live (NOT the benign L2-union class - likely
  manual keep-tail folds over folded ranges); audit when compaction next opened.
- Counter reconcile residuals (benign, log don't fix): ~-7 dup re-read; ~-352
  summary-framing delta (loosen test to <=500 or unify summary tokenizer);
  failed-read GHOST turns cost ~13 tok - failed reads should cost 0.
- Flag-contradiction rows (~300 with in_context/status desynced) - audit the
  mutators; not in the counter critical path.
- Startup chat-save (unexplained; possibly restore_clear save cascade) - confirm.
- Restore-then-continue = a ONE-LEVEL fork: turns after a restore live above the
  ceiling (103 stranded live). Settle semantics deliberately (auto-resume past-
  restore turns vs explicit restore_clear) - the bounded answer to branching;
  define the one level, build no tree. (append-only-spine s7.3.)

**UI / lifecycle:**
- **FRONTIER: refresh-button removal AUDIT** (491/493 watchers DONE, s4;
  DB-backed panels need controller SIGNALS, not watchers: snapshots,
  token inspector, pending approvals - verify each signal source before
  its button dies). Watcher double-fire dedupe = cosmetic, fold into the
  probe sweep. Original 491 spec (built):
  QFileSystemWatcher; path set rebuilt from active_files_rows() after each
  refresh; fileChanged -> debounced ~300ms singleShot -> refresh_active_files
  (stale glyph appears live - 490 verdict: useless without this). Then the
  refresh-button removal AUDIT panel-by-panel (verify each panel's signal
  source before its button dies; user req 2026-06-11: drop them ALL).
  s16 scars apply: no watcher at import time; guard deleted-widget slots.
  NOT done in 490: displayed-name sort keys (basename when full-path off) -
  carry into 491: DONE 492 (sort key = DISPLAYED name; numeric cols default
  desc on first click; re-read col hideable; one-shot fit/stretch in the col
  menu - theming item 6 prototype). Theming sweep upgrade (user req
  2026-06-11): per-table AUTO layout mode in the theme.py template - numeric/
  action cols QHeaderView.ResizeToContents, file col Stretch (elastic), plus a
  manual mode (current persisted widths); auto modes disable hand-resize, hence
  a per-panel toggle, not a default. Cost negligible at panel row counts. Stale GLYPH deactivated 492: status-cell
  amber + "N stale" count kept; glyph CODE retained in active_files.py for a
  future color-blind mode (re-enable = revert the three patch492 glyph lines).
- Terminal: execution-output HISTORY - per-command output ring + back/
  forward paging arrows in the terminal header (today a new command loses
  the old output). Pairs with the shell-respawn lockup item. (user req
  2026-06-11)
- B6 co-requisite: "add task to todo board" agent skill -> targets the B6
  `tasks` table (NEVER USER_TODO.md - s9 contract, human-only). Becomes an
  add_task WRITE_TOOL + skill when B6 lands. (user req 2026-06-11)
- **THEMING/LAYOUT REFACTOR (FRONTIER - next session, scope settled
  2026-06-11).** ONE ui_qt/shared/theme.py: shared QSS templates (table/tree,
  header sort bar, link buttons, titles, hairline seps) + density constants;
  every button/header/title a unified element. Core session: (1) theme.py,
  (2) ctx-files REBUILD as QTreeWidget on the template - QTableWidget rows
  can't shrink below cellWidget min height (the 471 fight); sections become
  parent items, actions via setItemWidget; re-verify column menu + sort +
  persistence, (3) highlight COLOR PICKER: button + preview swatch under the
  font-size grid (settings.py fonts container ~385), QColorDialog popup,
  settings['highlight_color'], QPalette.Highlight/HighlightedText applied
  after QApplication(sys.argv) (main.py:256) + live on change, (4) sort-arrow
  glyph convention into the template, (5) link_button :pressed click
  feedback (all panels inherit; refresh buttons feel dead today), (6)
  column context-menu extras in the template: one-shot "fit columns to
  content" + "stretch to panel" (NOT a persistent mode - fights manual
  widths), (7) skill-store detail pane alignment: drop the hairline under
  the title, shrink detail title so first text line aligns with the tree's
  first row, Pending-installs header grey (user reqs 2026-06-11). Sweep session 2: all panels adopt,
  color-blind palette, icon-vs-text setting. User req 2026-06-11.
- DONE 470-473 (context-files redesign). Residuals: density delta vs
  inspector (-> theming refactor); sort-indicator arrow lost with Qt-sort
  removal; rating/finding columns not sortable.
- Chat-render eviction badge: after evict/unload the read_file container in
  #chat still shows the bytes as live - push a store-resolved update to the
  container (id == tool_call_id) with an 'evicted - N tok reclaimed' badge +
  restore action in the 415 hover menu (tool_result_ids_in_span is the map).
  The assembled view must not lie (user req 2026-06-11). Own session.
- Terminal input lockup: after a broken command '[TERMINAL] shell not ready'
  blocks auto-send permanently - needs shell respawn/reset (live 2026-06-11).
- Workshop drag-and-drop section reorder + persisted order (user req
  2026-06-11). Explain-by-agent under chat/ask mode = F1 co-requisite (only
  mode literal today is 'agent'). Refresh-button audit: drop on signal-fed
  panels.
- Workshop splitter handle: pure-QSS has no grab-dot mark; custom
  createHandle paint if the invisible-until-hover strip annoys.
- pyeval twin (app opens a debug socket under --debug; terminal calls bridge
  slots/store fns live) -> then the in-app debug console as client #2 of the
  same dispatcher (s2).
- Copy-all batch blind spot: buildTranscript hits batch-container via the
  generic innerText fallback - port the 419 batch-halves descent.
- Container menus: turn-scoped ops (hide/restore/delete) - blocked on
  per-container stable IDs (Phase B).
- s11 stale assert: a literal WRITE_TOOLS set EXISTS on ToolRegistry - flip the
  assert + amend skill-system s4.2 caveat.
- session_start.sh owes G1 invoke-asserts (jailed write blocked / jail write
  passes / agent.json jail_roots read).
- docs/help/index.md link for security.md.
- Restart double-open + lifecycle (ELEVATED again by F6 hot-reload): in-app Restart
  does NOT re-exec (`sys.modules` cached - edited code never reloads). Fix =
  os.execv re-exec + single-instance guard + shutdown/startup progress (#45/#47).
  Own session; touches main_window/lifecycle, NOT the store.
- Monaco: agent edits must be ONE undo step (pushEditOperations + pushUndoStop on
  the EXISTING model; coexist with the 379 typewriter + 380 echo suppression).
- Monaco redownload needs full restart (cache-bust `monaco.html?v=<mtime>` or a
  restart notice). Low.
- apply_patch / write_file live-diff animation (read pre-write bytes or set
  live_diff).
- Auto-reload dirty-buffer guard (380/381 clobber unsaved Monaco edits on external
  change - add a dirty check).
- Server-log OFFLINE tail: log-file streaming continues when no llama server
  is connected - misleading "server running" impression at app start. Gate the
  tail on connection state; MAYBE a "fetch last 200 lines" button (undecided).
  (user req 2026-06-11; tail_source_state is the seam, 425-430.)
- s11 assert bug: ProposeSkillTool check greps the CLASS literal but
  registration uses the "propose_skill" string id - false !! every run; fix
  the assert in session_start.sh.
- Server-log polish: Clear button + auto-truncate over a size cap (tail BUILT
  425-430; flag injected at launch, YAML untouched). G2 redaction target.
- Settings profiles: named save/load presets + per-project override (user req
  2026-06-10; auto-save exists, profiles do not).
- llm_process.py = dead twin of shared/processes.py - dedup (joins the
  ReviewBridge-twice item).
- Mouse thumb-button tab back/forward (anchors gathered: central_tabs 184-284,
  app-level filter; check for existing MainWindow.eventFilter first).
- Wheel guard StrongFocus policy: settings children covered (432); other
  panels installing via wheel_filter.py helper get behavior but NOT the focus
  policy - set at their install sites when reported.
- monaco.py WheelDelayFilter: dead legacy delay lines below the 432 logic -
  strip on next touch.
- DevCenterWindow bottom strip (560x83) repaints continuously (442 trace -
  status LED/spinner?) - perf nuisance, audit.
- GPU-state + docker checks block GUI thread 150ms+ at startup (watchdog,
  live) - same infra-in-UI extraction (core/system_ops.py).
- "New chat" button (home = chat panel).
- PROBE/DEBUG cleanup sweep (user req 2026-06-11): leak-probe 236 in
  chat_render.js ~424 - DECIDED: remove or gate behind a 'render' debug
  channel (it spams every System Log view); [WHEEL2] prints in the wheel
  guard - promote to a 'wheel' channel or strip (the debug.py policy:
  long-lived probe -> channel, acute -> delete); PROBE494 arm-diagnostic in
  _ensure_skill_watcher - strip once the skill watcher is proven live; then
  flip the s11 kept-probe note. [FOCUSIN] prints join the sweep. ONE sweep session, all four.
- Dead skip-next plumbing sweep (393 leftovers); suspend-button tooltip.
- Chat-panel expand arrow grows downward; seq badges behind a debug channel.
- GPU-render force/disable toggle (diagnostic, #25).
- Help-system expansion: extend confirm()+Learn-more beyond snapshot-restore
  (context delete 154/197, explorer 159); docs/help is the product corpus.
- Preset selection not re-applied on restart (D1b restore vs preset-apply order).
- Export.txt: include selected-files tree ONCE (not per file).

**Model / infra:**
- Hardcoded "qwen3" adapter ids: resolve adapter_id from active model config -
  prerequisite for Gemma/API models; counting calibration is the only per-model
  piece. Reference shape = pi-ai: provider entry {baseUrl, api-kind, model metadata
  (contextWindow, maxTokens, reasoning, cost)}, runtime-registrable
  (RESEARCH_pi_harness.md).
- Infra-in-UI: settings.py runs docker/pkexec/systemctl in Qt slots (778-874; 859
  sync + no timeout = latent freeze) -> extract `core/system_ops.py`, async via
  signals. (Also a G4 portability blocker.)
- Thread deleteLater leak (`_insp_threads`/`_tok_threads` 1663/1721) -> add
  `finished.connect(deleteLater)`.
- Bare-except audit -> route through debug.log, narrow specifically (some are
  deliberate GUI-degrade guards).
- Phase-D residuals: ~208ms `_drive` glyph repaint (low); ReviewBridge defined
  twice - dedup; GPU-read watchdog blocks ~152ms at startup -> worker.
- agent_controller further split - opportunistic only (`_finish_tail` DEFERRED).
- Skills <-> Token-Inspector unification (one span model, two disagreeing lenses):
  group Skill-log per name (active pinned, past collapsed); inspector skill group
  expandable into spans; cross-panel click-to-highlight. (#39/#43/#44.)
- Naming debt `hidden`->`dropped` (Phase B); test cruft gitignore+rm; comment-diet
  skill (KEEP anchors/WHY; TRAP: never touch patch-anchor lines).
- Eviction-model refinements (decide in B5, do NOT hot-fix): staleness ignores
  `in_context==2`; provenance finding-pointer; two-eviction-kinds = record-don't-
  build. (context-mgmt s5, s7.)
- Minor/cosmetic: inactive-turn section routing (acceptable); terminal multi-line
  paste mangling (`insertFromMimeData`); stuck read_file spinner on reread
  (`instrStop`); `web channel attached` fires 4-5x (idempotent, collapse
  eventually).
- **Concept sync owed (the s3 ledger debt):** engineering-lessons +~12 entries (411-421 adds: detached-clone innerText; anonymous chat wrappers + top-level batch split; z-index host-chain lift; bash !-expansion in quoted JS; abort-on-rerun = idempotency guard; CDP wrong-view target);
  context-management L2 mechanics + G2 pointers; skill-system thinking-router +
  405 rules; append-only-spine redaction extension. Next checkout.

---

## 10. USER INBOX (pointer)

The human's todos/ideas live in `docs/USER_TODO.md` - read every session,
agent-append-only (the agent acts and reports in the baton, never edits or deletes;
the human removes items). Contract: `READ_FIRST_CLAUDE s9`. The 2026-06-08 triaged
list is archived at `docs/legacy/USER_TODO_2026-06-10.md`; every live item from it
is carried in s8/s9 above (tagged #N where it sets the spec); [PARKED] ideas
(select-all search results #2; "local-dev" rename #42) live only in the archive.

---

## 11. RECONCILE-FIRST GREP BLOCK (run before trusting any line)

`session_start.sh` runs this; it asserts the claims above against disk. A roadmap is
a CLAIM until verified.

- schema `user_version` **expect 31** (`store_db.py` `_set_user_version(...,31)`).
- **Phase-A on disk:** `context_manifest` (+`full_tokens`, `is_duplicate_of`,
  `staleness_score`) in store_cleanup; drop/collect/delete + `_delete_eligible`;
  the four cleanup tools in tool_registry (delete gated by `allow_agent_delete`).
  Token Inspector: NO Qt sort engine; Python-side sort.
- **INVOKE-asserts (import-resolves != call-resolves):**
  `context_manifest('qt_session')` returns in_assembler turns with tokens>0;
  `loaded_files_in_context` not None; **rollup_summaries invoked per session**
  (404: stubbed LLM, tmp DB copy, timeout 20) - the 399 class surfaces at step
  zero, not live.
- **store_db base:** connect/append_event/next_seq/_migrate in `core/store_db.py`;
  ImportFrom-walk asserts NO session_store import inside store_db (329). **NEW
  (403/403b):** `import store_compaction` FIRST resolves (the back-edge is dead);
  `_message_from_row`/`_serialize_tool_calls` live in store_db; store_db has a
  REAL `import json as _json` STATEMENT (ast Import-node walk, not grep - the
  403b docstring scar: grep matched text inside the module docstring).
- **Phase-D on disk:** git_tools + shims; shared/threads thread classes;
  chat_replay_manager; bridge.py; file_tree_state; FileTreeModel `self.checked` +
  modelLoaded restore; no singleShot settle; `_reapply_checks` REMOVED; 338
  `_apply_selection` rebuilds `model.checked`.
- skill folder homes (`*/SKILL.md`); use_skill/end_skill + the one gate;
  skill_spans LIFO; `## ACTIVE SKILL` two hits in ai_client; NO literal
  WRITE_TOOLS constant.
- **bounded-DOM pair BOTH present:** `folded_turn_dom_ids` AND
  `window.pruneFoldedTurns`.
- `load_active_context` skips `in_context=0` (correct, don't "fix").
- **G2 positive (423-451):** READ_TOOLS deny-list; secret_scan at the ONE
  gate; protect_paths + propose_skill registered; pending_skills carve-out in
  is_policy_bearing; install_pending_skill in skills.py.
- **G1 positive (411-414):** core/sandbox_policy.py present;
  ToolRegistry.execute carries the patch412 block; AgentService
  sandbox_jail=True default; agent.json jail_roots set.
- **NEGATIVE (still-unbuilt):** `tokens_folded` absent (s8-C real build); NO
  MCP client; NO
  PluginAPI; NO pyeval socket.
- **B1 positive:** snapshots table + create/restore code present (339-355).
- leak-probe 236 REMOVED (528 session) - s11 expects ZERO '[leak-probe]' hits.
- HEAD branch durable (no orphaned shadow-only commits).
