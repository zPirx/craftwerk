# Engineering Lessons — Concept Reference

> **What:** The hard-won discipline of building Dev-Center — how to debug (probe first), how to
> avoid the drift that one-quantity-two-algorithms creates, and the specific traps that have each
> cost multiple sessions. The "how we work here" doc; read it before touching unfamiliar code.
> **Roadmap home:** ROADMAP_V11 §6 (lessons pointer), §7 (invariants); READ_FIRST_CLAUDE §4, §4a,
> §6, §7, §14.
> **Code anchors (illustrative, not exhaustive):** `core/compaction.py`
> (`compute_context_tokens`, `estimate_tokens` — the one token algorithm); `core/debug.py`
> (channel chokepoint: `log`, `register_channel`, `_ENABLED`); `core/session_store.py` +
> `core/store_cleanup.py` (the lazy-import-at-call-site seam — the 335 class);
> `core/store_db.py` (the base module that killed the store_* cycle — the ast.parse-can't-catch
> case); `ui_qt/assets/chat_render.js` (`pruneFoldedTurns`); `ui_qt/agent_controller.py` +
> `ui_qt/shared/threads.py` (`_StoreScanThread` — store/compute off the GUI thread).
> **Patches:** distilled from the whole history; sharpest sources: the read-stacking saga (~10
> rounds), 96 (diagnostic crash), 100 (evict), 116–119 (render extraction), 208 (`QGroupBox`
> NameError), 233→234→235 (whitelist→blacklist OOM), 218–224 (hide/restore ~12 rounds), 290–298
> (the freeze chased wrong across 6 sessions), 329/335/336 (verbatim-extraction call-resolution),
> 313–319/338 (the D1b multi-writer source-of-truth).
> **Patches (last-verified):** patch406.
> **Status:** living discipline — append new lessons here as they're paid for.

---

## 1. ONE-PARAGRAPH ESSENCE

Most pain in this project came from acting on an unverified mental model: patching the assumed
artifact instead of the real one, trusting a handoff that claimed work which wasn't on disk, or
maintaining two algorithms for one quantity that then drifted. The discipline is the inverse:
**confirm the mechanism before you touch it** (probe, don't re-theorize); **one source of truth
means one ALGORITHM, not one call site**; **the assembled view can lie — descend to raw rows**;
and **a roadmap (or a handoff, or a "VERIFIED" claim) is a CLAIM until you've seen it on disk.**
Probes are cheap and stay applied until the fix is proven; a failed fix is a signal that the model
is wrong, not an invitation to guess again.

---

## 2. THE MENTAL MODEL

### 2.1 The cost asymmetry that justifies all of it
A probe costs one line and one round-trip. A wrong fix costs a round-trip *plus* a corrupted mental
model *plus* (when patches stack) a `.bak` swamp that takes a git-stash recovery to escape. The
whole discipline is buying down the expensive failure with the cheap action.

### 2.2 Layers lie; raw rows don't
There are several views of the same data — the in-memory message list, the assembled context, the
rendered DOM, the SQLite rows. They can disagree. The **store is the source of truth** (counter,
context-files table, chat render all read it); the raw rows win over any assembled view. Pain came
from patching the in-memory prompt, then the staging path, then the wrong table — each an unverified
guess at which layer the bug lived in.

### 2.3 One quantity, one algorithm
Any quantity computed in two places by two algorithms will drift. The cure is always the same: one
function, called from both the decision site and the display site.

### 2.4 Resolution has layers: syntax → import → call → runtime
A moved/extracted function can pass an earlier layer and fail a later one, and the early green is
*misleading confidence*. `ast.parse` proves syntax. An import-assert proves the NAME resolves. But a
shim that re-exports a function does NOT prove its INTERNAL calls resolve, and none of those prove Qt
thread-affinity or runtime behaviour. Every extraction must be checked at the layer it can break, not
the layer that's easy to check (§5.1, §5.9).

---

## 3. DATA SHAPE

*(This doc is discipline, not a data structure. The "shapes" are the verifiable invariants — see §7
/ ROADMAP §7.)* The artifacts a lesson typically touches:
- **The store** — `.dev_center/session_store.db`, the append-only spine; the UI's source of truth.
- **A probe** — a one-line `global_logs.append("[TAG] …")` (acute) or a `debug.log(channel, …)` call
  (subsystem; `core/debug.py`).
- **A patch** — `patches/NN_name.py`, one heredoc, `--dry-run`/`--revert`, anchored.

---

## 4. THE ALGORITHM (the procedures, step by step)

### 4.1 Probe-first debugging (HARD RULE — READ_FIRST_CLAUDE §4a)
1. A complex fix that fails to fix the bug ONCE → the next step is a **PROBE, not another fix**. One
   failed attempt means the mental model is wrong.
2. Confirm WHICH LAYER and WHICH ARTIFACT before patching. Read the named file's columns/anchors
   first; resolve ambiguity by CONFIRMING, never reconstructing from memory.
3. The assembled view can lie; descend to raw rows when assembled and raw disagree.
4. A probe is cheap to add and cheap to revert. **Probes stay applied until the fix is PROVEN on disk
   and confirmed.** When the user asks for debug code, ADD IT; the request overrides confidence.
5. Promote a long-lived probe to a debug channel; don't let raw `global_logs.append` debug lines creep
   back as permanent instrumentation (§7 invariant). **Build the instrument that measures the symptom
   BEFORE theorizing** — the `watchdog` GUI-stall sampler named the 290-298 freeze in one run after 6
   sessions of wrong theory.

### 4.2 One algorithm, two call sites
Build the shared algorithm ONCE, before the second consumer. On disk: the token counter
(`compute_context_tokens`, called from the decision site AND the display site); the L2 roll-up core
(UI thread + agent tool); the skill/agent gate (one point, two callers); the `context_manifest`
keystone (Inspector + cleanup skill). Never two algorithms for one quantity.

### 4.3 Pre-flight a patch (READ_FIRST_CLAUDE §4)
`--dry-run`: match every anchor the exact expected count, `ast.parse` each `.py`, write nothing, print
`🔍 DRY RUN OK` or `❌ ABORT (nothing written): <reason>`. `.py` → `ast.parse` in the gate; `.js` →
`node --check` AFTER apply (stage the temp as `*.js` — a Python brace-counter mis-tokenizes regex, so
`node --check` is the only honest JS validator). `cat -A` before anchoring when a match fails — pasted
output normalizes whitespace/escapes.

### 4.4 Stacked-patch recovery (READ_FIRST_CLAUDE §7)
When patches stack on one region AND behaviour breaks: STOP patching. Reverting a middle `.bak` rewinds
later edits. `git stash` to a clean HEAD, confirm the app runs clean, then rebuild in SMALL
separately-committed steps, each verified on disk before the next. Beats chained reverts AND one big
re-patch — both re-create the swamp. **COMMIT between batches** so a later revert can't roll past a
working fix (the 290-293 clobber).

### 4.5 Verify at the layer that can break (the extraction checklist)
For a verbatim-extraction-behind-a-shim (the D3/322/329 pattern): (1) `ast.parse` — syntax; (2)
import-assert — the public name resolves through the shim; (3) **INVOKE-assert — call the moved
function and assert its VALUE/invariant**, because an internal helper call may be unbound in the new
module (§5.9); (4) for QObject/Slot/QThread crossing a module boundary, `pytest test_agent_review.py`
before AND after. Skipping (3) is what made the 335 bug invisible for a full session.

---

## 5. SEMANTICS & EDGE CASES (the specific traps, each named)

### 5.1 `ast.parse` validates SYNTAX, not NAME RESOLUTION
A new import or a method that must exist on all subclasses passes `ast.parse` but breaks at
construction. Grep the import block + subclass tree as dry-run reasoning. Cost paid: the `re` NameError
on every skill load; `QGroupBox` (patch208); `_select_visible_results` (patch165).

### 5.2 A bare `except: pass` that swallows the real error is itself a bug
It hid the `AgentService.messages =` setter crash (a read-only Qt property has no setter) that wiped
compactions, for two rounds; it hid the 270c hashlib NameError that left dedup inert; it hid the 335
NameError that returned tokens=0. **Log the traceback, never swallow.** Top-level slots: try/except
that LOGS.

### 5.3 "Delete the block" can delete more than its PURPOSE
Extract by writing a NEW file, not splicing the minefield. When a block mixes concerns, enumerate what
leaves before deleting. Cost paid: Slice-1 of the render extraction took bridge+libs+scroll out with
the render layer; the 318 trace-block over-cut took live statements (the 320 re-cut excised whole
try/except units only).

### 5.4 Resolve removals from the STORE, not inferred from flat DOM structure
`#chat` is FLAT — tool/think/skill containers are siblings of `.msg` bubbles and many carry no
`data-turn-id`. The 233 **whitelist** ("remove everything not a survivor") nuked the panel (495 nodes
→ 14, black screen). The 234/235 **blacklist** (remove only store-named ids; absent id = no-op) is
safe. `folded_turn_dom_ids` names the ids; `pruneFoldedTurns` removes only those.

### 5.5 A "VERIFIED" claim is a CLAIM until seen on disk
Patch 234 claimed "VERIFIED — removed 24 folded node(s)" but only the store half was on disk; the JS
consumer `window.pruneFoldedTurns` was ABSENT, so the guarded call `if(window.pruneFoldedTurns)`
silently no-op'd and the OOM was never fixed. Patch 235 found it a session later. **Check, don't
trust** — this is why every session opens with the ROADMAP §11 reconcile.

### 5.6 Data-correct + paint-wrong points at the change handler, not the data path
The explorer selection-paint arc: data right, paint wrong → the bug was in the change handler (proxy
`setData(CheckStateRole)` must run with the handler LIVE, not under `_is_updating` suppression), not
the data path. To kill an emit storm, disconnect the specific CONSUMER, never `blockSignals` the
source (which also blocks the paint) — the D1b glyph saga.

### 5.7 A diagnostic must not perturb what it measures
The 96 counter crash: the instrument changed the measurement. `debug.py`'s sinks are crash-safe; the
channel system is headless-safe (lazy `global_logs`).

### 5.8 A stray tag after `EOF` silently drops the command
A pasted `</parameter>` (or any tag/whitespace) after the closing `EOF` triggers `[TERMINAL] shell not
ready — command not sent` and the command vanishes with no output. The `EOF` line must be the LAST
line bare (the sole exception is the single dry-run invocation, READ_FIRST_CLAUDE §1.1). No output?
Suspect this FIRST.

### 5.9 Verbatim-extraction breaks CALL resolution while passing IMPORT resolution (the 335 class)
When 322/329 moved `context_manifest` / `loaded_files_in_context` into sibling modules behind
re-export shims, the PUBLIC function resolved (the shim re-exports it) but an INTERNAL helper call
(`_message_from_row`, `_current_seq_value`) was unbound in the new module. A bare except (§5.2) ate the
`NameError`, so `context_manifest` returned tokens=0 for every turn and the Token Inspector showed only
Instructions — for a full session, while the §11 IMPORT-asserts stayed green the whole time (importing
a name ≠ surviving a call). Fix: lazy-import the helpers at call site (335/336). Guard: the §11 block
now INVOKES + asserts the VALUE, not just imports (337). **Rule:** a health-check that imports but never
invokes is blind to this class — always invoke + assert the moved function's invariant (§4.5 step 3).

### 5.10 ast.parse cannot catch an import CYCLE (the store_* case)
The `store_*` family imported spine primitives by re-exporting back through `session_store`, which
re-imported the family at EOF — a bottom-import cycle. `ast.parse` validates each file's syntax and
sees nothing wrong; the cycle only manifests at import time under a specific load order. Caught by an
**ImportFrom-walk assert** (does `store_db` import `session_store`? → must be no) after extracting the
primitives to a base module both sides depend on (patch329). External review verified the cycle was
real before the fix. (append-only-spine §4.5, §6.7.)

### 5.11 Two write-paths to one source of truth = a half-synced source (the D1b 338 case)
`FileTreeModel.checked` (the D1b checked-path source of truth, 313-319) had two writers: a source-side
`setCheckState` under an `_is_updating` guard (so `on_item_changed` early-returns and `_sync_checked`
never fires) AND the patch110 proxy repaint that DOES route through `on_item_changed` but is
`if target:` CHECKED-ONLY. Result: checks reached `model.checked`, unchecks never did — the set only
ever grew, so a preset-deselect cleared the glyph but not the source (export/copy read the stale set).
Fix: an authoritative source-walk rebuild of `model.checked` from real checkstate before the emit — a
third writer that's guard/timing-independent (patch338). **Rule:** when one source of truth has
multiple writers each handling a different subset, the subsets must union to the whole, or add a
backstop that rebuilds from ground truth.

### 5.12 No store/compute on the GUI thread (the freeze class)
The 290-298 freeze: the context/token pillar leaked GUI-thread blocking from scattered synchronous
refreshes (inspector rebuild + token recompute + skill_spans + `_on_finish` tail, all on the GUI thread
per tool event). Cured by threading the store/compute layer via the reusable `_StoreScanThread`
primitive — panels receive DATA via a queued signal and only RENDER. Refresh by ONE chokepoint, gated +
debounced; scattered manual refreshes caused BOTH the freeze AND a stale-panel bug.

### 5.13 Near-greedy sampling makes a thinking model loop (383/384)
The re-read/one-minute loop was NOT a prompt problem: stream_llama hardcoded
temperature 0.3, and Qwen3 thinking mode degenerates into "Done. Wait." churn
under near-greedy sampling (~80% of the lost minute in the captured trace).
Fix: model-spec sampling (overridable) + an after-edit ground-truth echo so the
model trusts its own edit. The hypothesized prompt-only fix was wrong - capture
a trace and MEASURE before blaming prompts.

### 5.14 A per-signal debounce is not a coalesced debounce (386)
QFileSystemWatcher fired twice; each got its own debounce timer, so a second
reload ran mid-typewriter and typed stale-offset fragments into new text.
Coalesce the debounce, suppress self-echo (old==new -> skip), and cancel any
live animation before a plain reload. A debounce that doesn't coalesce across
signals only delays the race.

### 5.15 Error paths must close UI state (394)
The L2 bar stayed open forever because the error return skipped the
compaction_end emit - the begin/end envelope only closed on success. Every UI
begin/end pair must emit the end on EVERY exit path (ride the error on the same
end event).

### 5.16 The extraction class repeats - INVOKE the keystone (399)
The 335 class struck again: store_compaction's 323 extraction left `_json`
unimported, the function's own except ate the NameError, and live L2 rollups
failed silently for sessions. Found only by a headless probe with a STUBBED
LLM. Rule: every keystone path gets a stubbed invoke-assert in the s11 block
(rollup_summaries added by 404, tmp-DB, timeout-wrapped) - the class surfaces
at step zero, not in production.

### 5.17 Insertion heuristics can land inside a module docstring (403b)
A patch inserting `import json as _json` after "the first import-like line"
matched import-looking TEXT inside store_db's module docstring: the insert was
valid AST, grep-matchable, and completely inert - ast.parse, the idempotency
grep, and the smoke were all blind. Anchor insertions on real STATEMENTS;
verify an import exists by ast Import-node walk, never by grep.

### 5.18 An invoke-assert is only as good as the branch it exercises (404)
The 403 smoke invoked `_message_from_row` with role='user' - the one codec
branch that never touches `_json` - so the 403b breakage passed its own
verification. Smoke the branch that USES the moved dependency (assistant/
tool_result here); a dependency-free branch proves nothing.

---

## 6. DESIGN DECISIONS & RATIONALE

### 6.1 Probes over theories (READ_FIRST_CLAUDE §4a, §7)
**Decision:** after one failed fix, probe. **Rejected:** re-theorize and re-patch. **Why:** the
read-stacking bug took ~10 rounds of theory-stacking; one probe of `self.messages` vs the store would
have shown the layer immediately. The hide/restore bug cost ~12 rounds the same way; the freeze cost 6
sessions until a watchdog measured it.

### 6.2 The store is the source of truth, not the in-memory list
**Decision:** counter/table/render all read the store. **Rejected:** trusting the in-memory message
list. **Why:** patching the in-memory prompt did nothing visible — the render replays from the store.

### 6.3 Probe vs permanent channel (READ_FIRST_CLAUDE §4a, ROADMAP §2)
**Decision:** one-shot `global_logs.append` for an ACUTE single-bug hunt; a permanent named **channel**
(`core/debug.py`) for a subsystem watched over weeks. **Rejected:** leaving raw `global_logs.append`
lines in as permanent instrumentation (a §7 invariant violation). **Why:** acute and chronic
instrumentation have different lifetimes; the chokepoint (`debug.log`) keeps the permanent kind
disciplined.

### 6.4 Architectural courage; scope containment
**Decision:** propose the deeper fix, zero band-aids; but stabilize ONLY the critical path during a bug
and LOG unrelated debt (ROADMAP §9) rather than folding it in. **Why:** band-aids accrete; in-scope
creep turns a one-bug session into a swamp.

### 6.5 Write-new-file extraction over splice
**Decision:** extract by writing a new file behind a stable seam (the `window.*` contract for render; a
base module for the store_* family). **Rejected:** splicing a mixed-concern block in place. **Why:**
§5.3 — deletion takes more than its purpose; the boundary, not the language, is what makes a layer
swappable. **And verify at the breakable layer** (§4.5) — write-new-file is safe from over-cut but still
exposed to the call-resolution class (§5.9).

### 6.6 Decoupling, not line-count, is the refactor goal
**Decision:** the Phase-D refactor targeted COUPLING (git isolated, replay testable, the FileTreeModel
race killed), not raw line-count; `agent_controller`/`session_store` stayed large by design.
**Rejected:** splicing a working God-Class to chase a smaller number. **Why:** that is high-churn,
low-gain, and risks regressions — exactly why D4 theming was deferred. Split a concern when it causes
active pain (a freeze, a circular import), opportunistically, not in a dedicated shrink session.

---

## 7. OPEN QUESTIONS (deferred)

*(This doc distils settled discipline; it has no open questions of its own.)* The standing INVARIANTS
these lessons protect (ROADMAP §7, do not regress):
- the append-only event spine (overlays, not mutation; user-delete the one carve-out);
- the strict JS/Python boundary (`window.*` + `QWebChannel`);
- thread-safety (`QThread` + queued Signals; validate `test_agent_review.py` before AND after any
  controller move);
- the single token-counter source of truth;
- the shared skill/agent-mode gate (never a second gate);
- the debug-channel chokepoint (no raw `global_logs.append("[TAG]")` creep);
- the bounded-DOM invariant (after a fold, no `in_context=0` node in `#chat`; store-resolved removals);
- the store_* base-module dependency (siblings import from `store_db`, never re-export-cycle back). 403 killed the LAST back-edge
  (store_compaction; s11 asserts compaction-first import resolves);
- the G1 jail and F6 plugin/MCP tools EXTEND the one gate - never a second
  gate; post-G2, secrets never enter the spine (boundary redaction is the
  design, scrub the remedy).

---

## 8. INTERACTIONS

### 8.1 With every concept doc
These lessons are cross-cutting: the one-algorithm rule is why `context_manifest` mirrors the assembler
(context-management §4.3); the spine-authoritative rule is why the active-skill line is injected not
stored (skill-system §5.3); the store-resolved-removal rule is the bounded-DOM invariant
(context-management §8.4); the call-resolution class (§5.9) is the cleanup pillar's expensive scar
(context-management §5.7); the cycle case (§5.10) is the spine's base-module extraction
(append-only-spine §4.5).

### 8.2 With the working agreement
`READ_FIRST_CLAUDE` is the *enforced* form of this discipline (HARD RULES §0, §4, §4a, §7); this doc is
the *rationale* — why each rule exists and what it cost. Read the working agreement to know what to do;
read this to know why.

### 8.3 With the patch log
Each lesson cites the patch(es) that paid for it. `patches/README_patches.md` holds the per-incident
mechanics (and the locked `ROOT:`/`GOTCHA:`/`LESSON:` tags make those greppable); this doc holds the
generalized rule.

---

## 9. VERIFICATION (the invariants, as runnable checks; `PYTHONPATH=src`)

### 9.1 One token algorithm — both call sites route through it
```
grep -rn 'compute_context_tokens' src/dev_center --include=*.py
```
Expect the definition (`compaction.py`) + a decision-site call (`ai_client.py`) + a display-site call
(`agent_controller.py`). No second token algorithm anywhere.

### 9.2 No raw debug-line creep (the channel chokepoint holds)
```
grep -rn 'global_logs.append' src/dev_center --include=*.py | grep -iv 'probe'
```
Expect near-empty — permanent instrumentation goes through `debug.log(channel,…)`.

### 9.3 Bounded-DOM pair both present (the 235 lesson)
```
grep -n 'pruneFoldedTurns' src/dev_center/ui_qt/assets/chat_render.js
grep -n 'def folded_turn_dom_ids' src/dev_center/core/session_store.py
```
BOTH must exist — the store half can be present while the JS half is missing and the guarded call
silently no-ops (§5.5).

### 9.4 The store_* cycle stays dead (§5.10)
```
PYTHONPATH=src python3 -c "
import ast, pathlib
src = pathlib.Path('src/dev_center/core/store_db.py').read_text()
bad = [n for n in ast.walk(ast.parse(src))
       if isinstance(n, ast.ImportFrom) and n.module and 'session_store' in n.module]
print('cycle imports:', len(bad)); assert not bad"
```

### 9.5 The invoke-assert (§5.9 — import-resolves ≠ call-resolves)
```
PYTHONPATH=src python3 -c "
from dev_center.core.session_store import context_manifest
tok = sum(i['tokens'] or 0 for i in context_manifest('qt_session') if i.get('in_assembler'))
print('tok:', tok); assert tok > 0, 'the 335 class regressed'"
```

### 9.6 Thread-affinity guard (before AND after any controller move)
```
PYTHONPATH=src python3 -m pytest -q tests/test_agent_review.py
```
(Ask before running tests — READ_FIRST_CLAUDE §2. Flag it; don't skip it on a thread-affinity move.
`pytest-qt` must be installed or the guard is silently inert.)

---

## 10. GLOSSARY / POINTERS

- **probe** — a cheap one-line log to confirm a mechanism; acute (`global_logs.append`) or promoted to
  a **channel** (`debug.log`).
- **the assembled view** — any derived projection (in-memory list, assembled context, DOM); can lie.
  The **store** (raw rows) is truth.
- **one algorithm** — a quantity computed by ONE function called from all sites; never duplicated.
- **the swamp** — the stacked-`.bak` corruption state; escaped via `git stash` to a clean HEAD (§4.4).
- **a CLAIM** — any roadmap line, handoff, or "VERIFIED" note not yet seen on disk.
- **the seam** — a stable boundary (`window.*` contract; a base module) that makes a layer swappable.
- **the 335 class** — verbatim-extraction breaks call resolution while passing import resolution; a
  bare except hides it; invoke + assert, don't just import (§5.9).
- **the resolution layers** — syntax → import → call → runtime; verify at the layer that can break
  (§2.4, §4.5).
- **Roadmap §refs:** §6 (lessons pointer), §7 (invariants), §9 (loose ends).
- **READ_FIRST_CLAUDE §refs:** §4 (pre-flight), §4a (probe-first), §6 (guardrails), §7 (commits &
  recovery), §14 (scars).
