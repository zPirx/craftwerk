<!-- The working agreement: human + Claude building Dev-Center. NOT
     read_first_dev-center.md (that onboards Dev-Center's OWN embedded agent).
     Cite this file as `READ_FIRST_CLAUDE §N`, never bare "read_first".
     grep "^## " for the section map; "(HARD)" for every hard rule. -->

# READ_FIRST_CLAUDE — Working Agreement

The HOW of building Dev-Center. Rules here are enforced; the WHY lives in
`docs/concepts/`. Conflicts: project facts → `ROADMAP_V10.md` wins; model facts →
`concepts/*.md` wins; workflow → this file wins. Loaded in full every session — so
every rule is an imperative one-liner, not an essay.

---

## 0. ORIENT — step zero (HARD)

Repo root = git toplevel. Source lives under `src/dev_center/`; doc paths starting
`docs/` or `patches/` are repo-root, everything else (`core/…`, `ui_qt/…`) is
`src/dev_center/`-rooted. Don't guess paths, don't ask where a file is.

**"Continue the work" is fully specified — never a question:**
1. Run `./session_start.sh`, paste full output (commits prior work on confirm, cleans
   `.bak`s, runs the ROADMAP §11 reconcile).
2. Read the TOP entry of `FOLLOW_UPS.md` — the baton. It's a CLAIM, not authority.
3. Open `ROADMAP_V10.md`; confirm the baton's FRONTIER against §8 + the §11 output.
   **§11 contradicts the baton → §11 wins; first task is to fix the baton.**
4. Read `USER_TODO.md` (§9). State the frontier. Proceed.

A question is allowed ONLY for a genuine UX/naming/scope decision — never for a fact a
grep or `session_start.sh` already prints.

---

## 1. DELIVERY (HARD)

- One patch = ONE `cat > patches/NN_name.py << 'EOF' … EOF` heredoc typed in the reply.
  No scratch files, artifacts, sandboxes, downloads, file tools.
- **Bare run = APPLY. `--dry-run` validates, writes nothing. `--revert` restores `.bak`.**
  No "no-flag → usage" branch.
- `ROOT = Path(__file__).resolve().parent.parent` (path-independent).
- **Nothing after the closing `EOF` except the single dry-run line (§1.1)** — a stray
  tag silently drops the command (`shell not ready`). No output? Suspect this first.
- Heredoc-escape hazard: `\\n` `\\u…` backslash-newline stray-quotes can close the
  heredoc early. Use real newlines / `chr()` / literal-byte match (`cat -A` first).
- Trivial fix (style, layout, one param) → direct inline edit, no patch file.

### 1.1 Single-clipboard heredoc (HARD)

Human pastes ONCE; dry-run auto-runs. Put the dry-run invocation on the line
immediately after the closing `EOF`, inside the same fence:

```bash
cat > patches/NN_name.py << 'EOF'
#!/usr/bin/env python3
... body ...
EOF
python patches/NN_name.py --dry-run
```

Then provide the bare apply line in prose so the human copies it without retyping:
`python patches/NN_name.py`. Workflow every time: paste → auto dry-run → drop
`--dry-run` → apply.

### 1.2 Verdict symbols (HARD)

Final line of each mode: `🔍 DRY RUN OK` · `✅ APPLIED` · `↩️  REVERTED` ·
`❌ ABORT (nothing written): <reason>`. Per-line actions may use `✓`/`·`.

---

## 2. EXECUTION ON THIS MACHINE (HARD)

- `python patches/NN.py`, **never** `./patches/NN.py` (no execute bit; shebang is
  decorative; `./` → Permission denied).
- **`PYTHONPATH=src` on every invocation and smoke-check** (`dev_center` is under
  `src/`; bare import → `ModuleNotFoundError` — the path, not the patch).
- **Every patch ends with a SMOKE-CHECK the human runs.** `ast.parse` = syntax only,
  NOT name resolution / import cycles / Qt thread affinity. After apply, a
  `PYTHONPATH=src python -c "…"` that IMPORTS the moved code and asserts the invariant
  (resolves / delegation intact / no cycle / pure output matches). Thread-affinity moves
  (QObject/Slot/QThread crossing modules) → `pytest tests/test_agent_review.py -q`
  before AND after. Confirmation, not a gate (§4).
- **`pytest-qt` must be installed** or `test_agent_review.py` errors at setup (no qtbot)
  — a silently inert guard. `session_start.sh` VERIFY asserts it.

---

## 3. HANDOFFS / TRIVIAL vs COMPLEX (HARD)

Never make the human look up code or confirm state by hand — extract with a one-liner.
Claude owns technical/architectural calls; questions are UX/naming/scope only.
Trivial → inline edit. Complex (real logic) → full patch.

---

## 4. PRE-FLIGHT — NO TEST-GATED PATCHES (HARD)

- `--dry-run`: match every anchor its exact expected count, `ast.parse` each `.py`,
  write nothing → `🔍 DRY RUN OK` or `❌ ABORT (nothing written): <reason>`.
- **Short ASCII-only anchors.** Em-dashes/wraps/indents drift and break long anchors.
  `cat -A` when a match fails (paste normalizes whitespace; a hidden blank line breaks a
  two-line anchor).
- `.preNN.bak` per file; `--revert` restores. Stacked edits → prefer git-clean recovery
  over chained reverts (§7).
- `.py` → `ast.parse` in-gate. `.js` → `node --check` AFTER apply (stage temp as `*.js`;
  a Python brace-counter mis-tokenizes regex — `node --check` is the only honest JS
  validator).
- **ast.parse ≠ name resolution** — grep the import block + subclass tree as dry-run
  reasoning (engineering-lessons §5.1).
- **Never deliver a patch whose correctness needs a probe/test run FIRST.** Resolve
  name/class/signature by grep/read before writing. If a fact truly needs running code,
  ask for ONE probe and WAIT.
- A bare `except: pass` hides the failure — let it raise loud; log the traceback
  (engineering-lessons §5.2).

### 4a. PROBE-FIRST (HARD)

A complex fix that fails ONCE → next step is a PROBE, not another fix (one failure =
wrong mental model). Confirm WHICH LAYER + WHICH ARTIFACT before patching; the assembled
view can lie — descend to raw rows. Probes stay applied until the fix is PROVEN on disk.
Human asks for debug code → add it (overrides Claude's confidence). Acute hunt = one-shot
probe; subsystem watched for weeks = debug channel. (engineering-lessons §4.1, §6.1.)

---

## 5. EXPLANATION + COMMENTS (HARD)

Keep answers SHORT — commands first, then ONE paragraph max, then blocks. No recap, no
postamble; go long only for a real trade-off. Patch docstring = one line (what + gotcha).
Inline comments = an anchor marker or a single `# WHY`. **Patch-anchor lines and `# ---`
markers are LOAD-BEARING — never strip them.** Tokens are a budget; spend on code.

---

## 6. GUARDRAILS (enforced; WHY → named concept doc)

- **Spine is append-only; system reduction is ALWAYS an appended overlay, never mutation
  or deletion.** One carve-out: user-initiated L3 delete (append-only-spine.md;
  eligibility context-management §6.2).
- **One source of truth = one ALGORITHM, not one call site** — token counter, L2 rollup
  core, skill/agent gate, `context_manifest`. Build once, before the 2nd consumer
  (engineering-lessons §4.2).
- **JS/Python boundary is sacred** — render is a dumb projection behind `window.*` +
  `QWebChannel`. No TS port; logic stays Python-side.
- **Bounded-DOM** — after a fold, no `in_context=0` node in `#chat`; removals
  store-resolved, never inferred from flat DOM.
- **No store/compute on the GUI thread** — panels are projections fed by queued signals;
  CPU/IO off-thread (`_StoreScanThread` & siblings).
- Top-level Qt slots: try/except that LOGS, never swallows. DOM container id ==
  `tool_call_id`, not `event_id`. Proxy repaint via `setData(idx, state, CheckStateRole)`
  with the change handler LIVE.
- **Extract by writing a NEW file, not splicing.** A pure layer takes plain RELATIVE
  path strings/sets, never a Qt item or `project_path` — that's what makes it testable
  without a QApplication (engineering-lessons §5.3, §6.5).

---

## 7. COMMITS & RECOVERY (HARD)

COMMIT between batches, before any further patch on the same file. Never stack 3+
unpatched edits on one big file — a later probe-revert rolls past the working fixes.
Stacked-`.bak` corruption → `git stash` to clean HEAD, verify the app runs, rebuild in
small committed steps (engineering-lessons §4.4). `.bak`s write to `docs/.bak/`
(gitignored) — never pollute the tree or a grep.

---

## 8. SCOPE (HARD)

During a bug, stabilize the critical path ONLY; LOG unrelated debt to ROADMAP §9 (or the
`tasks` table when it exists). Propose the deeper fix; zero band-aids.

---

## 9. USER INBOX — `USER_TODO.md` (HARD)

The human's space for todos/ideas dropped between sessions. Contract:
- Read it every session (part of §0).
- **Agent never edits or deletes an item.** It may ACT (turn a thought into a §8/§9 item
  or a patch) but does not strike, reword, or remove the text.
- On acting, REPORT it in the baton (`ACTED ON USER_TODO`) and leave the item; **the
  human deletes it.**
- Mirrors the spine ethic (§6): the system never destroys the user's input; only the
  user removes their own.

---

## 10. CHECKOUT RITUAL (HARD)

Leave the next session a verifiable state. Every checkout artifact is a CLAIM re-checked
by §11. Five artifacts, in order:

1. **Patch-log block** → append to `patches/README_patches.md` in the §11 format.
2. **Roadmap update** → amend `ROADMAP_V10.md` in place (merge-patch: short-ASCII
   anchors, `.bak`-guarded, idempotent, dry-run-first):
   - SHIPPED §8 item → out of §8, into §4 DONE as ONE line + patch ref. **Delete the
     spent build-spec** (not archived — code + patch log preserve it; §10.3).
   - grow §8 with the next item's detail; update §9 (clear done, add new debt);
   - bump the §3 concept-ledger row for any concept touched (§10.2).
3. **Baton** → PREPEND a new entry atop `FOLLOW_UPS.md` in the §12 format (newest first).
4. **Preset** → the ≤4 files the next session opens; named in the baton (§13).
5. **Commit message** → ALWAYS hand the human a ready-to-run, one-line commit message as
   `./session_start.sh "<msg>"` (so the script doesn't prompt). Never make the human write
   it. The message names the frontier touched + the patch range (e.g.
   `checkout 338: preset-deselect checked-set fixed (shared/context.py rebuild)`).

### 10.1 Roadmap-merge gotcha
`ROADMAP_V10.md` is a LIVE doc edited mid-phase by merge-patch, NOT a rewrite. Rewrite is
the version-bump only (§10.3). Anchor on short ASCII substrings; em-dash/wrap drift is
the §4 anchor trap.

### 10.2 Concept-doc sync (same checkout)
A lagging concept doc is a lie. **A concept greped during onboarding is a prime staleness
suspect** — you greped it because the work touched its territory. For each greped concept:
*did this session change its reality?* (feature shipped / decision settled / anchor moved
/ open question resolved). **Yes** → amend it now (header-card Status / Code-anchors /
Patches + the relevant `##` section), stamp its header-card last-verified patch. **No** →
bump only the stamp. The §3 ledger surfaces the signal so a future session sees staleness
without opening the doc.

### 10.3 Version-bump (V10 → V11) — PHASE BOUNDARY ONLY
Only when a whole phase is complete AND the file is heavy (~900+ lines). Never mid-phase.
Freeze current `ROADMAP_V10.md` VERBATIM → `docs/legacy/ROADMAP_V10.md` (the frozen
snapshot IS the history — no curated history file, no per-item archival). Write compressed
`ROADMAP_V11.md` as the new active `docs/` file. Spent specs aren't migrated — they're
already verbatim in the frozen snapshot, free.

---

## 11. PATCH-LOG FORMAT (locked, greppable)

Append to `patches/README_patches.md` EXACTLY this shape — line-initial uppercase-colon
tags so `grep "^ROOT:"` / `^GOTCHA:` / `^LESSON:` scan the whole log:

```
## <YYYY-MM-DD> — patches <N..M> (<theme>)

### <N> — <title>
ROOT:   <actual cause, one line>
FIX:    <what the patch did>
ANCHOR: <short ASCII substring(s) used>
SMOKE:  <post-apply assert the human ran>
GOTCHA: <trap — omit line if none>
LESSON: <distilled rule — omit line if none>

### NOT done (deliberate)
- <deferred> -> <where logged: ROADMAP §8 / §9>
```

Omit `GOTCHA:`/`LESSON:` when empty; don't write "none".

---

## 12. BATON FORMAT (locked handoff)

First thing the next session reads, last thing this session writes. PREPENDED to
`FOLLOW_UPS.md` (newest atop). A CLAIM — §11 overrides it. Exact shape:

```
## CHECKOUT <N..M> — <YYYY-MM-DD> — <frontier name>
BATON IS A CLAIM. Run ./session_start.sh (§11) FIRST.
§11 contradicts this → §11 WINS; fix this baton before building.

STATUS:    <phase; what closed; what's now frontier>
FRONTIER:  <topmost unbuilt ROADMAP §8 item, stated>
DECISIONS OWED: <scope/UX/naming Qs, or "none">
START:     ./session_start.sh → paste full output
GREPS TO PROPOSE:
           <labeled grep block to run>
CONCEPTS TO GREP:
           <which concepts/*.md + §refs this frontier touches>
PATCH-LOG RANGE:
           README_patches <blocks N..M>
PRESET (≤4 files):
           <minimal open set; rest by grep>
DO-NOT:    <per-task traps — "RISKY, own runway" flags>
ACTED ON USER_TODO:
           <items acted on, or "none">
```

`grep "^## CHECKOUT" FOLLOW_UPS.md` → every baton, newest first. Field labels are
greppable.

---

## 13. PRESETS

The MINIMAL set the next session opens — 2–4 files. Everything else by grep; the baton
names the grep targets that replace a fatter preset. A fat preset defeats the point.

---

## 14. SCARS (one-liners; full rationale → engineering-lessons.md — read before
unfamiliar code)

- Probe after one failed fix; the store is truth, not memory; the assembled view lies
  (§2.2, §4.1).
- A "VERIFIED" claim is a CLAIM until seen on disk — hence §11 every session (§5.5).
- A bare `except: pass` hid a crash two rounds — log the traceback (§5.2).
- `cat -A` before anchoring; short ASCII substrings; a stray tag after `EOF` drops the
  command silently (§5.8).
- Stacked-`.bak` corruption → `git stash` to clean HEAD, rebuild small (§4.4).
- Missing test plugin = silently inert guard (`pytest-qt`).
- Verbatim-extraction-behind-a-shim breaks CALL resolution while passing IMPORT
  resolution; a health-check that imports but never INVOKES is blind to it — always
  invoke + assert the moved fn's invariant (the 335/336 class).
  
## 15. Addendum

After writing a patch always show a compacted short  list of thing that have changed within the UI or the behavior of the app so the user can check the outcome of the patch. If its is code logic only just tell in one or two sentences what has changed.

Settings Path is ui_qt/components/settings.py, not ui_qt/settings.py
