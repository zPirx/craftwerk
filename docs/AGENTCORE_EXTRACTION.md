cat > docs/AGENTCORE_EXTRACTION.md << 'EOF'
<!-- The plan-of-record for extracting dev-center's agentic core into a standalone,
     shippable package (`agentcore`) that BOTH dev-center (Qt host) and rldeck
     (FastAPI host) depend on. Supersedes the "copy files into rldeck" strategy in
     AUTOPILOT_PORT_PLAN.md. ASCII-only. Cite as `extraction sN`. The s3 API surface
     is DISK-VERIFIED against docs/dev_center_ref/code/ (2026-06-24). -->

# agentcore - Extraction Plan

## 0. THE DECISION (why this supersedes the copy-port)

Two codebases run adapted COPIES of the same agentic-context engine:
- **dev-center** `src/dev_center/core/` - the mature original (one-gate ToolRegistry,
  sandbox, secret-scan, skills, KB, snapshots, L1/L2/L3 removal ladder, schema v31).
- **rldeck** `apps/rldeck/api/services/autopilot/` - an adapted port (dict-native
  loop, named sessions, run_id re-keying, RLDECK_PROJECT_ROOT) that ALSO grew
  features dev-center lacks (auto-hygiene, budget surfacing, dup-cleanup).

Running two adapted forks means every patch on either side DIVERGES them. The port
plan's "copy dev-center files into rldeck" bakes the divergence in permanently.

**Decision:** extract the engine ONCE as `agentcore`; both apps become HOSTS that
depend on it. dev-center's Qt UI and rldeck's React+FastAPI UI are two consumers of
one core. A bug fixed once is fixed everywhere. This is rldeck's Phase 4-6, reframed
from "port" to "adopt the shared package."

## 1. THE BOUNDARY IS ALREADY CLEAN (proof, 2026-06-24)

`grep -rn "PySide|from ui_qt|import ui_qt|QtCore|QtWidgets|Signal|Slot" src/dev_center/core/`
returned ZERO UI references - every hit was `db.connect()` (sqlite, not Qt signals).
dev-center's own invariant holds on disk: "render is a thin projection behind the
window.* contract; core has no idea a UI exists." The UI->core arrow never reverses.

This means extraction is a PACKAGING move (draw a boundary, sever the few leaks, fix
imports), NOT a rewrite. The hard part is not separating core from Qt - that is
already done. The hard part is the s7 MERGE (reconciling rldeck's adapted data shapes
back into the shared core).

## 2. PACKAGE LAYOUT - sibling first, own repo later

**Phase A (dev/merge): sibling directory, in-tree, editable-installed.**
- `src/dev_center/core/` -> `agentcore/` (a sibling top-level package in the
  dev-center tree), with its OWN `pyproject.toml` so it is installable while in-tree.
- dev-center imports `agentcore` instead of `dev_center.core`.
- This changes NOTHING functionally - pure rename + import fix. The s1 grep proves
  nothing reaches into core except through what becomes the public API.

**Phase B (stabilized): split to its own repo.**
- Only AFTER the s3 API stops moving and the s7 merge settles. `git filter-repo`
  `agentcore/` out to a standalone repo. Premature splitting locks an interface still
  being reshaped, and cross-boundary refactoring (constant during the merge) is
  friction across two repos.

**Why not own-repo now:** during steps 1-3 (s6) you refactor ACROSS the core<->host
line every session. Two repos during that churn buys nothing. The `-e` install (s5)
gives full independence-of-source without the repo split.

`agentcore` is the product; dev-center is its FIRST host; rldeck is its SECOND.

## 3. PUBLIC API SURFACE (DISK-VERIFIED against dev_center_ref/code/, 2026-06-24)

The real module-level symbols on disk. The package exposes a `Session` facade +
`execute_tool` + the assembler + the event stream (s4); most of the store internals
stay private.

**The one gate - `tool_registry.py`:**
- `Tool` base: `confirmation_message`, `execute`, `to_schema`@42 (auto-gen schema -
  this DELETES rldeck's hand-maintained TOOL_SCHEMAS + llm_tool_generator.py).
- `ToolRegistry`: `register`@67, `get_schemas`@74, `get_tool`@77, **`execute`@94 = THE
  one gate**. `ToolResult` dataclass (content/is_error/terminate/details/live_diff).
- ~35 concrete Tool subclasses: file edit (ApplyPatch/ReplaceRegex/ReplaceText/
  WriteFile), read/search (ReadFile/SearchFileContent/SearchFiles/ListDirectory),
  context (ListSummaries/RollupSummaries/DropTurns/DeleteTurns/ContextManifest/
  EvictContext), skills (UseSkill/EndSkill), bash (ExecuteBash), workspace/preset/
  selection tools. BROADER than rldeck's 29 - dev-center has file-editing + bash +
  workspace tools rldeck lacks.

**The assembler + compaction + snapshots - `store_compaction.py`:**
- `load_active_context`@122 - THE central assembler read.
- `rollup_summaries`@378 (L2), `supersede_summaries`@478, `summary_manifest`@343,
  `load_folded_range`@291, `folded_turn_dom_ids`@260.
- `create_snapshot`@500 / `get_snapshot`@531 / `active_restore_ceiling`@547 /
  `restore_snapshot`@573 - the snapshot system rldeck STUBBED.

**Removal ladder + secrets - `store_cleanup.py`:**
- `drop_turns`@12 / `_delete_eligible`@21 / `delete_turns`@63 /
  `delete_turns_with_log`@152 - the L3 carve-out ladder.
- `collect_dropped`@181, `context_manifest`@204, `scrub_secret`@456 (G2
  supersede+delete).

**Session writes - `session_store.py`:**
- `save_turns`@144, `set_turn_status_range`@209 (the drop/hide family rldeck needs to
  unblock its drop_turns), `load_turns`@287, `mark_out_of_context`@333,
  `ensure_session`@39, `timeline`@61.

**Files / findings - `store_files.py`:**
- `evict_turns`@204 / `restore_evicted`@236 / `evicted_stubs`@257.
- `save_finding`@297 (KB findings - rldeck re-keys to run_id).
- `loaded_files_in_context`@566 (the Files-panel port, rldeck Phase 5/6).
- `disk_delta(s)`@128/146, `stage_or_load_file`@31, `newest_incontext_contents`@106.

**Store base - `store_db.py`:**
- `connect`@212, `append_event`@277, `next_seq`@270, `_migrate`@233, `db_path`@34.
- `_message_from_row`@334 (the manifest enrichment rldeck needs for token/in_assembler).
- `list_pending_tasks`@306 (B6 continuations).

**Security trio:** `sandbox_policy.py` (`Decision`@46; check_read/check_write/
check_bash/is_policy_bearing per pipeline-ref) + `secret_scan.py` (scan/redact) +
`store_skills.py` (skill spans).

**LLM seam:** host supplies the concrete adapter + tool set; core never hardcodes a
provider (rldeck's BaseLLMAdapter/LlamaCppAdapter is HOST code).

## 4. THE HOST CONTRACT - the event bus (ALREADY EXISTS, verified)

Core already emits an append-only EVENT STREAM (`events` table, one seq clock). That
stream IS the API surface between core and host. Extraction does not "add an API" - it
EXPOSES the stream that exists and stops hosts reaching past it.

**The bus is built:** `ai_client.AgentLoop`@464 carries `subscribe(callback)`@487 +
`emit(AgentEvent)`@490 + `run(prompt)`@639 + `compact_history`@501 + `request_stop`@494
+ `steer`@497. `agent_types.AgentEvent`@52 is the typed event (alongside
UserMessage/AssistantMessage/ToolResultMessage/CompactionMessage/ToolCall@6-52).

- Core appends events; host SUBSCRIBES and decides how to surface them:
  - Qt host -> queued Signals -> panels.
  - FastAPI host (rldeck) -> SSE/WebSocket -> React.
  - CLI host -> stdout.
- Host-specific concerns STAY in the host: rldeck's dict-native loop, OpenAI-dict
  edges, named sessions, SSE vocabulary, confirm-pause loop. rldeck's
  `codec.convert_to_llm` is a HOST adapter; core stays dataclass-internal.

**The loop is OPTIONAL.** rldeck deliberately does NOT use AgentLoop's
run-to-completion shape (`_execute_tools_parallel`@513, `_apply_batch_budget`@604) -
it keeps a re-entrant confirm-pause SSE loop. So agentcore must let a host EITHER drive
`AgentLoop.run`, OR drive `execute_tool` + the assembler itself (rldeck's path). The
`subscribe`/`emit` seam is shared; the run-loop is a convenience the host may bypass.

The contract: **core emits typed events + exposes the assembler/gate; the host
projects.** No host imports a core internal; no core module imports a host.

## 5. EDITABLE INSTALL - the dev workflow (set up at step 1, not "later")

Do NOT use a published-package dependency during the merge - a publish/bump/reinstall
loop per edit is unworkable while editing core + host together.

```
pip install -e /path/to/agentcore   # into BOTH dev-center's env AND rldeck_gpu
```

`-e` links the package to its SOURCE dir - edit `agentcore/`, both apps see it live,
no reinstall, no version bump. One source of truth, live in both apps. This is the
conda-env workflow ("update it in rldeck_gpu") pointed at the working tree.

Progression:
1. **Dev:** in-tree `agentcore`, both envs `pip install -e` the local path. Live.
2. **Stabilized:** own repo, `pip install git+https://...@tag` (or private index).
3. **Shipped:** pinned version in each app's requirements, bumped deliberately.

**GPU-env caveat:** `agentcore` is pure-Python (sqlite + tokenizer + logic), zero
heavy deps. An `-e` install into `rldeck_gpu` does NOT touch PyO3/TF/CUDA - risk-free.
Confirm agentcore declares no heavy deps before installing.

## 6. SEQUENCE - boundary FIRST, merge SECOND, finish-products THIRD

The instinct "finish dev-center, then add API, then port" is the SLOW path: while you
finish, both cores keep moving and DIVERGE further, raising the merge cost. Invert it -
draw the boundary now (it is 100% clean, s1), so both apps stop diverging, then
develop dev-center and rldeck as parallel consumers of a stable shared core.

1. **Draw the boundary (dev-center).** Rename core -> `agentcore/`, add its
   pyproject, fix dev-center imports, `pip install -e`. Prove dev-center runs
   UNCHANGED. Pure packaging. LOW risk (s1 grep).
2. **Define the host contract (s4).** The event bus already exists (AgentLoop.
   subscribe/emit) - make hosts subscribe rather than reach in; expose the loop as
   optional. Small.
3. **Merge rldeck's context advances into agentcore (s7).** THE real work - reconcile
   rldeck's adapted data shapes (dicts vs dataclasses, run_id re-keying) with
   dev-center's. Gets HARDER the longer it waits - do it sooner.
4. **rldeck depends on agentcore.** Swap rldeck's forked core for the package; keep
   rldeck's host layer (FastAPI/SSE/dict-loop/named-sessions). rldeck Phase 4 becomes
   "adopt the registry," not "port tool_registry.py."

## 7. THE MERGE IS BIDIRECTIONAL (not one-way dev-center -> rldeck)

dev-center's core is ahead on the GATE/SECURITY/MEMORY layer; rldeck's core advanced
the CONTEXT-HYGIENE layer. The shipped package is the UNION.

**dev-center core HAS, rldeck lacks (flow into rldeck):** one-gate ToolRegistry with
to_schema() auto-gen; sandbox_policy jail; secret_scan redaction; governed skill
spans + write_authority; KB (kb_notes/documents/FTS5) + L3 digest; snapshots
(create/restore-to-instant); the L2 rollup + L3 delete removal ladder;
set_turn_status_range (drop/hide family); _message_from_row (manifest enrichment);
manifest staleness_score; propose-not-enact on update_system_prompt.

**rldeck core HAS, dev-center lacks (flow into agentcore - the RLDECK_LEARNINGS file
is the manifest):** ephemeral introspection sweep (auto-collapse read-only tool
results); turn-end size cap (auto-evict oversized whales); cleanup_duplicates ACTION
(dev-center flags is_duplicate_of, never evicts); get_context_status budget tool +
hard_context_floor (local-VRAM surfacing); agent keep-from LLM resolver (dev-center
specs it, never built). The unified Context Management panel UX is HOST/view - stays
in rldeck, not core.

`docs/RLDECK_LEARNINGS_FOR_DEVCENTER.md` IS the upstream half of this merge list -
consume it at step 3.

## 8. DOC CASCADE (what these docs become)

- **AUTOPILOT_PORT_PLAN.md** - premise superseded. Phase 4-6 change from file-by-file
  port to "adopt agentcore." Add a header note pointing here so the next session does
  NOT start copy-porting. Full rewrite deferred until the boundary lands.
- **ROADMAP_V2.md s8** - Phase 4 reframes: "adopt agentcore's registry + sandbox +
  propose-staging" not "port tool_registry.py." s9 notes the harness arrives as a
  DEPENDENCY.
- **RLDECK_LEARNINGS_FOR_DEVCENTER.md** - role UPGRADES from "paste into dev-center
  planning" to "the upstream (rldeck->agentcore) half of the s7 merge manifest."
- **dev-center ROADMAP_V11.md** - the extraction becomes a real phase THERE (it is
  where the rename physically happens). Paste-alongside (cannot anchor-patch
  dev-center's tree from rldeck).

## 9. OPEN QUESTIONS / RISKS

- **PORT FROM THE LIVE TREE, NOT THE REF COPIES.** The frozen copies in
  `docs/dev_center_ref/code/` have a ONE-SPACE indent corruption on every line (paste
  artifact - `head` shows ` import json`, ` class ToolResult:`). They are fine as a
  READING reference (structure, line numbers, the verified s3 API) but will NOT parse
  as source. Extract from the clean live `src/dev_center/core/` in dev-center's tree
  (/home/dave/Progs/dev-center), never from the ref copies.
- **API surface (s3) is verified against the ref copies, but confirm the HOST import
  edges** before freezing the public/private split: `grep -rn "from.*core import|
  import.*core\." src/dev_center/ui_qt/` (what the Qt UI actually calls FROM core).
- **Data-shape reconciliation (s7, step 3) is the hard part.** rldeck adapted to
  OpenAI dicts + run_id keys; dev-center uses dataclasses + file-path keys. The
  package needs ONE internal representation; rldeck's dict-edge becomes a host adapter
  (codec already is this). DECISION leaning: agentcore standardizes on dataclasses
  (dev-center's shape, the larger/more-tested core); rldeck converts at its edge.
- **Schema reconciliation.** dev-center schema v31 vs rldeck's autopilot_store schema.
  The package owns ONE schema + migrations; rldeck's run_id additions become package
  schema, not a fork.
- **Repo split timing (s2 Phase B).** Split when the API stops moving - judgement call.
- **Naming.** `agentcore` is a placeholder. Pick before the repo split (it becomes the
  pip name).
