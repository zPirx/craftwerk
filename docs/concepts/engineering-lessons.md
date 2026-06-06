# Engineering Lessons — Concept Reference

> **What:** The hard-won discipline of building Dev-Center — how to debug (probe
> first), how to avoid the drift that one-quantity-two-algorithms creates, and the
> specific traps that have each cost multiple sessions. This is the "how we work
> here" doc; read it before touching unfamiliar code.
> **Roadmap home:** V8 §6 (engineering lessons), §7 (invariants); read_first §4a,
> §8, §9, §12.
> **Code anchors (illustrative, not exhaustive):** `core/compaction.py`
> (`compute_context_tokens` @166 — the one token algorithm); `core/debug.py`
> (channel chokepoint: `log` @157, `register_channel` @40, `_ENABLED` @35);
> `core/session_store.py` (`folded_turn_dom_ids` @1235 — store-resolved removal);
> `ui_qt/assets/chat_render.js` (`pruneFoldedTurns` @403); `ui_qt/agent_controller.py`
> (the guarded JS call @1491, `compute_context_tokens` display site @1578).
> **Patches:** the lessons are distilled from the whole history; sharpest sources:
> the read-stacking saga (~10 rounds), 96 (diagnostic crash), 100 (evict), 116–119
> (render extraction), 208 (`QGroupBox` NameError), 233→234→235 (whitelist→blacklist
> OOM), 218–224 (hide/restore ~12 rounds).
> **Status:** living discipline — append new lessons here as they're paid for.

---

## 1. ONE-PARAGRAPH ESSENCE

Most pain in this project came from acting on an unverified mental model: patching the
assumed artifact instead of the real one, trusting a handoff that claimed work which
wasn't on disk, or maintaining two algorithms for one quantity that then drifted. The
discipline is the inverse: **confirm the mechanism before you touch it** (probe, don't
re-theorize); **one source of truth means one ALGORITHM, not one call site**; **the
assembled view can lie — descend to raw rows**; and **a roadmap (or a handoff, or a
"VERIFIED" claim) is a CLAIM until you've seen it on disk.** Probes are cheap and stay
applied until the fix is proven; a failed fix is a signal that the model is wrong, not
an invitation to guess again.

---

## 2. THE MENTAL MODEL

### 2.1 The cost asymmetry that justifies all of it
A probe costs one line and one round-trip. A wrong fix costs a round-trip *plus* a
corrupted mental model *plus* (when patches stack) a `.bak` swamp that takes a
git-stash recovery to escape. The whole discipline is buying down the expensive
failure with the cheap action.

### 2.2 Layers lie; raw rows don't
There are several views of the same data — the in-memory message list, the assembled
context, the rendered DOM, the SQLite rows. They can disagree. The **store is the
source of truth** (counter, context-files table, chat render all read it); the raw
rows win over any assembled view. Pain came from patching the in-memory prompt, then
the staging path, then the wrong table — each an unverified guess at which layer the
bug lived in.

### 2.3 One quantity, one algorithm
Any quantity computed in two places by two algorithms will drift. The cure is always
the same: one function, called from both the decision site and the display site.

---

## 3. DATA SHAPE

*(This doc is discipline, not a data structure. The "shapes" here are the verifiable
invariants — see §7 / the roadmap §7.)*

The artifacts a lesson typically touches:
- **The store** — `.dev_center/session_store.db`, the append-only spine; the UI's
  source of truth.
- **A probe** — a one-line `global_logs.append("[TAG] …")` (acute) or a `debug.log(
  channel, …)` call (subsystem; `core/debug.py`).
- **A patch** — `patches/NN_name.py`, one heredoc, `--dry-run`/`--revert`, anchored.

---

## 4. THE ALGORITHM (the procedures, step by step)

### 4.1 Probe-first debugging (HARD RULE — read_first §4a)
1. A complex fix that fails to fix the bug ONCE → the next step is a **PROBE, not
   another fix**. No exceptions. One failed attempt means the mental model is wrong.
2. Confirm WHICH LAYER and WHICH ARTIFACT before patching. Read the named file's
   columns/anchors first; resolve ambiguity by CONFIRMING, never reconstructing from
   memory.
3. The assembled view can lie; descend to raw rows when assembled and raw disagree.
4. A probe is cheap to add and cheap to revert. **Probes stay applied until the fix is
   PROVEN on disk and confirmed** — never removed "in advance" or out of confidence.
   When the user asks for debug code, ADD IT; the request overrides confidence.
5. Promote a long-lived probe to a debug channel; don't let raw `global_logs.append`
   debug lines creep back as permanent instrumentation (§7 invariant).

### 4.2 One algorithm, two call sites
Build the shared algorithm ONCE, before the second consumer. Examples on disk: the
token counter (`compute_context_tokens` @compaction.py:166, called from the decision
site `ai_client.py:645` AND the display site `agent_controller.py:1578`); the L2
roll-up core (UI thread + agent tool); the skill gate (one point, two callers); the
`context_manifest` keystone. Never two algorithms for one quantity.

### 4.3 Pre-flight a patch (read_first §4)
`--dry-run`: match every anchor the exact expected count, `ast.parse` each `.py`,
write nothing, print `DRY RUN OK` or `ABORT (nothing written): <reason>`. `.py` →
`ast.parse` in the gate; `.js` → `node --check` AFTER apply (stage the temp as `*.js`
— the ESM loader rejects unknown extensions; a Python brace-counter mis-tokenizes
regex, so `node --check` is the only honest JS validator). `cat -A` before anchoring
when a match fails — pasted output normalizes whitespace/escapes.

### 4.4 Stacked-patch recovery (read_first §12)
When patches stack on one region AND behaviour breaks: STOP patching. Reverting a
middle `.bak` rewinds later edits. `git stash` to a clean HEAD, confirm the app runs
clean, then rebuild in SMALL separately-committed steps, each verified on disk before
the next. Beats chained reverts AND one big re-patch — both re-create the swamp.

---

## 5. SEMANTICS & EDGE CASES (the specific traps, each named)

### 5.1 `ast.parse` validates SYNTAX, not NAME RESOLUTION
A new import or a method that must exist on all subclasses passes `ast.parse` but
breaks at construction. Grep the import block + subclass tree as dry-run reasoning.
Cost paid: the `re` NameError on every skill load; `QGroupBox` @208;
`_select_visible_results` @165.

### 5.2 A bare `except: pass` that swallows the real error is itself a bug
It hid the `AgentService.messages =` setter crash (a read-only Qt property has no
setter) that wiped compactions, for two rounds. **Log the traceback, never swallow.**
Top-level slots: try/except that LOGS.

### 5.3 "Delete the block" can delete more than its PURPOSE
Extract by writing a NEW file, not splicing the minefield. When a block mixes
concerns, enumerate what leaves before deleting. Cost paid: Slice-1 of the render
extraction took bridge+libs+scroll out with the render layer.

### 5.4 Resolve removals from the STORE, not inferred from flat DOM structure
`#chat` is FLAT — tool/think/skill containers are siblings of `.msg` bubbles and many
carry no `data-turn-id`. The 233 **whitelist** ("remove everything not a survivor")
nuked the panel (495 nodes → 14, black screen). The 234/235 **blacklist** (remove only
store-named ids; absent id = no-op) is safe. `folded_turn_dom_ids`
(@session_store.py:1235) names the ids; `pruneFoldedTurns` (@chat_render.js:403)
removes only those.

### 5.5 A "VERIFIED" claim is a CLAIM until seen on disk
Patch 234 claimed "VERIFIED — removed 24 folded node(s)" but only the store half was
on disk; the JS consumer `window.pruneFoldedTurns` was ABSENT, so the guarded call
`if(window.pruneFoldedTurns)` silently no-op'd and the OOM was never fixed. Patch 235
found it a session later. The whole project history is handoffs asserting work that
wasn't there. **Check, don't trust.** (This is also why every session opens with the
§11 reconcile grep.)

### 5.6 Data-correct + paint-wrong points at the change handler, not the data path
The explorer selection-paint arc: the data was right, the paint was wrong → the bug
was in the change handler (proxy `setData(CheckStateRole)` must run with the handler
LIVE, not under `_is_updating` suppression), not the data path.

### 5.7 A diagnostic must not perturb what it measures
The 96 counter crash: the instrument changed the measurement. `debug.py`'s sinks are
crash-safe; the channel system is headless-safe (lazy `global_logs`).

### 5.8 A stray tag after `EOF` silently drops the command
A pasted `</parameter>` (or any tag/whitespace) after the closing `EOF` triggers
`[TERMINAL] shell not ready — command not sent` and the command vanishes with no
output. The `EOF` line must be the LAST line, bare. When a paste produces no output,
suspect this FIRST.

---

## 6. DESIGN DECISIONS & RATIONALE

### 6.1 Probes over theories (read_first §4a, §12)
**Decision:** after one failed fix, probe. **Rejected:** re-theorize and re-patch.
**Why:** the read-stacking bug took ~10 rounds of theory-stacking; one probe of
`self.messages` vs the store would have shown the layer immediately. The hide/restore
bug cost ~12 rounds the same way.

### 6.2 The store is the source of truth, not the in-memory list
**Decision:** counter/table/render all read the store. **Rejected:** trusting the
in-memory message list. **Why:** patching the in-memory prompt did nothing visible —
the render replays from the store.

### 6.3 Probe vs permanent channel (read_first §4a, V8 §2.5)
**Decision:** one-shot `global_logs.append` for an ACUTE single-bug hunt; a permanent
named **channel** (`core/debug.py`) for a subsystem watched over weeks. **Rejected:**
leaving raw `global_logs.append("[TAG]")` lines in as permanent instrumentation (a §7
invariant violation). **Why:** acute and chronic instrumentation have different
lifetimes; the chokepoint (`debug.log`) keeps the permanent kind disciplined.

### 6.4 Architectural courage; scope containment
**Decision:** propose the deeper fix, zero band-aids; but stabilize ONLY the critical
path during a bug and LOG unrelated debt (V8 §9) rather than folding it in. **Why:**
band-aids accrete; in-scope creep turns a one-bug session into a swamp.

### 6.5 Write-new-file extraction over splice
**Decision:** extract by writing a new file behind a stable seam (the `window.*`
contract for render). **Rejected:** splicing a mixed-concern block in place. **Why:**
§5.3 — deletion takes more than its purpose; the boundary, not the language, is what
makes a layer swappable.

---

## 7. OPEN QUESTIONS (deferred)

*(This doc has none of its own — it distills settled discipline. The invariants it
protects are tracked in roadmap §7; the loose ends it warns about are in roadmap §9.)*

The standing INVARIANTS these lessons protect (roadmap §7, do not regress):
- the append-only event spine (overlays, not mutation; user-delete the one carve-out);
- the strict JS/Python boundary (`window.*` + `QWebChannel`);
- thread-safety (`QThread` + queued Signals; validate `test_agent_review.py` before
  AND after any controller move);
- the single token-counter source of truth;
- the shared skill/agent-mode gate (never a second gate);
- the debug-channel chokepoint (no raw `global_logs.append("[TAG]")` creep);
- the bounded-DOM invariant (after a fold, no `in_context=0` node in `#chat`;
  store-resolved removals).

---

## 8. INTERACTIONS

### 8.1 With every concept doc
These lessons are cross-cutting: the one-algorithm rule is why `context_manifest`
mirrors the assembler (context-management §4.3); the spine-authoritative rule is why
the active-skill line is injected not stored (skill-system §5.3); the
store-resolved-removal rule is the bounded-DOM invariant (context-management §8.4).

### 8.2 With the working agreement
`read_first_dev.md` is the *enforced* form of this discipline (HARD RULES §0, §4a,
§11); this doc is the *rationale* — why each rule exists and what it cost to learn.
Read the working agreement to know what to do; read this to know why.

### 8.3 With the patch log
Each lesson cites the patch(es) that paid for it. The patch log
(`README_patches.md`) holds the per-incident mechanics; this doc holds the
generalized rule.

---

## 9. VERIFICATION (the invariants, as runnable checks)

### 9.1 One token algorithm — both call sites route through it
```
grep -rn 'compute_context_tokens' src/dev_center --include=*.py
```
Expect the definition (`compaction.py:166`) + a decision-site call (`ai_client.py`)
+ a display-site call (`agent_controller.py`). No second token algorithm anywhere.

### 9.2 No raw debug-line creep (the channel chokepoint holds)
```
grep -rn 'global_logs.append' src/dev_center --include=*.py | grep -iv 'probe'
```
Expect near-empty — permanent instrumentation should go through `debug.log(channel,…)`.

### 9.3 Bounded-DOM pair both present (the 235 lesson)
```
grep -n 'pruneFoldedTurns' src/dev_center/ui_qt/assets/chat_render.js
grep -n 'def folded_turn_dom_ids' src/dev_center/core/session_store.py
```
BOTH must exist — the store half can be present while the JS half is missing and the
guarded call silently no-ops (§5.5).

### 9.4 Thread-affinity guard (before AND after any controller move)
```
PYTHONPATH=src python3 -m pytest -q tests/test_agent_review.py
```
(Ask before running tests — read_first §1. Flag it; don't skip it on a Phase-D move.)

---

## 10. GLOSSARY / POINTERS

- **probe** — a cheap one-line log to confirm a mechanism; acute (`global_logs.append`)
  or promoted to a **channel** (`debug.log`).
- **the assembled view** — any derived projection (in-memory list, assembled context,
  DOM); can lie. The **store** (raw rows) is truth.
- **one algorithm** — a quantity computed by ONE function called from all sites; never
  duplicated.
- **the swamp** — the stacked-`.bak` corruption state; escaped via `git stash` to a
  clean HEAD (§4.4).
- **a CLAIM** — any roadmap line, handoff, or "VERIFIED" note not yet seen on disk.
- **the seam** — a stable boundary (`window.*` contract) that makes a layer swappable.
- **Roadmap §refs:** §6 (lessons), §7 (invariants), §9 (loose ends).
- **read_first §refs:** §4 (pre-flight), §4a (probe-first), §8 (guardrails),
  §9 (scope), §11 (checkout), §12 (postmortem).
