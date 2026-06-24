
<!-- The working agreement: human + Claude building Dev-Center. NOT
     read_first_dev-center.md (that onboards Dev-Center's OWN embedded agent).
     Cite this file as `READ_FIRST_CLAUDE sN`, never bare "read_first".
     grep "^## " for the section map; "(HARD)" for every hard rule. ASCII-only -
     sole exception: the s1.2 verdict glyphs inside runtime print strings. -->

# READ_FIRST_CLAUDE - Working Agreement

The HOW of building Dev-Center. Rules here are enforced; the WHY lives in
`docs/concepts/`. Conflicts: project facts -> `ROADMAP_V11.md` wins; model facts ->
`concepts/*.md` wins; workflow -> this file wins. Loaded in full every session - so
every rule is an imperative one-liner, not an essay.

---

## 0. ORIENT - step zero (HARD)

Repo root = git toplevel. Source lives under `src/dev_center/`; doc paths starting
`docs/` or `patches/` are repo-root, everything else (`core/...`, `ui_qt/...`) is
`src/dev_center/`-rooted. Don't guess paths, don't ask where a file is.

**"Continue the work" is fully specified - never a question:**
1. Run `./session_start.sh`, paste full output (commits prior work on confirm, cleans
   `.bak`s, runs the ROADMAP s11 reconcile - including the baton check: exactly ONE
   `docs/FOLLOWUP_*.md`).
2. Read the single `docs/FOLLOWUP_*.md` - the baton. It's a CLAIM, not authority.
3. Open `ROADMAP_V11.md`; confirm the baton's FRONTIER against s8 + the s11 output.
   **s11 contradicts the baton -> s11 wins; first task is to fix the baton.**
4. Read `USER_TODO.md` (s9). State the frontier. Proceed.

A question is allowed ONLY for a genuine UX/naming/scope decision - never for a fact
a grep or `session_start.sh` already prints.

**Doc taxonomy (settled 2026-06-10):** the workflow truth lives in the roadmap, the
patch log, the baton, this file, and `docs/concepts/`. `.dev_center/knowledge/` is
the EMBEDDED agent's project memory - external research may be archived there as an
artifact, but every workflow-relevant actionable goes into the roadmap. Never confuse
the two homes.

**Doc homes (settled 2026-06-10):** live baton = the single `docs/FOLLOWUP_*.md`;
superseded batons = `docs/legacy/followups/`; frozen roadmaps =
`docs/legacy/roadmaps/`; archived inboxes = `docs/legacy/`. s11 asserts the layout.

---

## 1. DELIVERY (HARD)

- **Merge-edits and code changes** = ONE `cat > patches/NN_name.py << 'EOF' ... EOF`
  heredoc typed in the reply. No scratch files, sandboxes, downloads, file tools.
- **Full rewrites and NEW standalone docs** (a roadmap version-bump, this file, a
  fresh concept doc) = an inline ARTIFACT (plain .md), one per reply; the human
  saves it. Nothing to anchor on -> nothing to merge-patch. Install steps (mv/sed)
  ride alongside as a fenced bash block.
- **Bare run = APPLY. `--dry-run` validates, writes nothing. `--revert` restores
  `.bak`.** No "no-flag -> usage" branch.
- `ROOT = Path(__file__).resolve().parent.parent` (path-independent).
- **Nothing after the closing `EOF` except the single dry-run line (s1.1)** - a
  stray tag silently drops the command (`shell not ready`). No output? Suspect this
  first.
- Heredoc-escape hazard: backslash-escapes and stray quotes can close the heredoc
  early. Use real newlines / `chr()` / literal-byte match (`cat -A` first).
- Trivial fix (style, layout, one param) -> direct inline edit (a fenced sed/bash
  block), no patch file.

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

Then provide the bare apply line in its own fenced block (s5). Workflow every time:
paste -> auto dry-run -> drop `--dry-run` -> apply.

### 1.2 Verdict symbols (HARD - applies to EVERY mutating command, not only patches)

Final line of each mode, glyph INCLUDED in the print string:

```
print("🔍 DRY RUN OK")
print("✅ APPLIED")
print("↩️ REVERTED")
print("❌ ABORT (nothing written): <reason>")
```

Per-line actions use `✅` / `.` marks. These glyphs are the ONLY sanctioned
non-ASCII bytes in the workflow - they live in runtime print strings ONLY, never
in doc prose or anchors (the V10 anchor trap stays dead).

### 1.3 Confirmation prints (HARD)

**Every heredoc or fenced command that MUTATES state - appends a patch-log block,
writes/moves a baton, archives a doc, deletes, duplicates - must print a
confirmation naming the file and the action, plus one countable fact** (line
count, block count, file list) the human can eyeball. A silent heredoc is
indistinguishable from a dropped one (the stray-tag trap). Shape:

```bash
cat >> patches/README_patches.md << 'EOF'
... block ...
EOF
echo "✅ APPENDED patches/README_patches.md ($(grep -c '^## ' patches/README_patches.md) blocks, $(wc -l < patches/README_patches.md) lines)"
```

Same for baton moves (`echo "✅ MOVED <old> -> docs/legacy/followups/"`), archive
ops, and rm/mv lines. No mutation without an echo.

---

## 2. EXECUTION ON THIS MACHINE (HARD)

- `python patches/NN.py`, **never** `./patches/NN.py` (no execute bit; `./` ->
  Permission denied).
- **`PYTHONPATH=src` on every invocation and smoke-check** (`dev_center` is under
  `src/`; bare import -> `ModuleNotFoundError` - the path, not the patch).
- **Every patch ends with a SMOKE-CHECK the human runs** - as a fenced bash block
  (s5). `ast.parse` = syntax only, NOT name resolution / import cycles / Qt thread
  affinity. After apply, a `PYTHONPATH=src python -c "..."` that IMPORTS the moved
  code, INVOKES it, and asserts the invariant. Thread-affinity moves
  (QObject/Slot/QThread crossing modules) -> `pytest tests/test_agent_review.py -q`
  before AND after. Confirmation, not a gate (s4).
- **An invoke-assert must exercise the BRANCH that uses the moved dependency** - a
  smoke that hits only the dependency-free branch is blind (the 404 lesson; the 403
  smoke invoked the one codec branch that never touched `_json`).
- **Never pipe an interactive script through grep/head/tail** - its prompt lands in
  the pipe buffer and the run looks hung. `./session_start.sh` runs plain; filter
  the PASTED output, not the live stream.
- **`pytest-qt` must be installed** or `test_agent_review.py` is a silently inert
  guard. `session_start.sh` VERIFY asserts it.

---

### 2.1 LIVE DEBUG SEAM (use it BEFORE probe-patches)

- For any UI/JS behavior question, PREFER the live seam over probe-patch +
  relaunch cycles: the human runs `./run.sh --debug` (CDP on :9222), Claude
  hands `python tools/jseval.py '<expr>'` one-liners.
- jseval auto-targets the view containing `#chat` (the app runs MULTIPLE web
  views); `--list` shows all targets.
- ALWAYS single-quote the JS expression - bash history-expands `!` inside
  double quotes and splices old commands into the JS (live scar).
- Hover/click behavior is testable by DISPATCHING events
  (`el.dispatchEvent(new MouseEvent('mouseover', {bubbles:true}))`); CSS
  `:hover` styling does NOT respond to synthetic events - state machine via
  jseval, look-and-feel by real mouse.
- Test seams exported for this purpose (e.g. `window._copy415`) are
  DELIBERATE, not leaks - keep them.
- Python-side twin (pyeval socket) is a ROADMAP s9 item, not built.

## 3. HANDOFFS / TRIVIAL vs COMPLEX (HARD)

Never make the human look up code or confirm state by hand - extract with a fenced
one-liner. Claude owns technical/architectural calls; questions are UX/naming/scope
only. Trivial -> inline edit. Complex (real logic) -> full patch.

---

## 4. PRE-FLIGHT - NO TEST-GATED PATCHES (HARD)

- `--dry-run`: match every anchor its exact expected count, `ast.parse` each `.py`,
  write nothing -> `🔍 DRY RUN OK` or `❌ ABORT (nothing written): <reason>`.
- **Short ASCII-only anchors.** Wraps/indents drift and break long anchors; legacy
  docs still carry em-dashes/arrows (`cat -A` when a match fails; paste normalizes
  whitespace). New docs are ASCII-only by rule - written so anchors can't drift
  this way again.
- **Insertion anchors must be real STATEMENTS, never "the first import-like line"**
  - a module docstring can contain import-looking text, and code inserted into a
  string literal passes ast.parse, matches grep, and does nothing (the 403b scar).
- `.preNN.bak` per file, written to `docs/.bak/`; `--revert` restores. Stacked
  edits -> prefer git-clean recovery over chained reverts (s7).
- `.py` -> `ast.parse` in-gate. `.js` -> `node --check` AFTER apply (a Python
  brace-counter mis-tokenizes regex - `node --check` is the only honest JS
  validator).
- **ast.parse != name resolution** - grep the import block + subclass tree as
  dry-run reasoning (engineering-lessons s5.1).
- **Never deliver a patch whose correctness needs a probe/test run FIRST.** Resolve
  name/class/signature by grep/read before writing. If a fact truly needs running
  code, ask for ONE probe and WAIT.
- A bare `except: pass` hides the failure - let it raise loud; log the traceback.
- **A persistence-path failure must surface where the human LOOKS** (System
  Log channel), never only `logging.warning` - a swallowed warning hid a
  total write failure for ~160 patches (489). Deliberate keep-the-UI-alive
  catches still REPORT.

### 4a. PROBE-FIRST (HARD)

A complex fix that fails ONCE -> next step is a PROBE, not another fix (one failure
= wrong mental model). Confirm WHICH LAYER + WHICH ARTIFACT before patching; the
assembled view can lie - descend to raw rows. Probes stay applied until the fix is
PROVEN on disk. Human asks for debug code -> add it (overrides Claude's confidence).
Acute hunt = one-shot probe; subsystem watched for weeks = debug channel.
(engineering-lessons s4.1, s6.1.)

---

## 5. EXPLANATION + COMMANDS + COMMENTS (HARD)

- Keep answers SHORT - commands first, then ONE paragraph max, then blocks. No
  recap, no postamble; go long only for a real trade-off.
- **EVERY runnable command lives in a fenced ```bash block - no exceptions.** Greps,
  smoke-checks, apply lines, commit lines, one-liners: all of them. Inline prose
  commands have no copy button and force retyping. One block per copy-paste unit;
  related commands that run together share one block.
- Patch docstring = one line (what + gotcha). Inline comments = an anchor marker or
  a single `# WHY`. **Patch-anchor lines and `# ---` markers are LOAD-BEARING -
  never strip them.** Tokens are a budget; spend on code.
- After every patch: a compacted list of what changed in the UI/behavior so the
  human can check the outcome; logic-only change -> one or two sentences (s15).

---

## 6. GUARDRAILS (enforced; WHY -> named concept doc)

- **Spine is append-only; system reduction is ALWAYS an appended overlay, never
  mutation or deletion.** One carve-out: user-initiated L3 delete; secret redaction
  = supersede + delete through the same machinery (ROADMAP s0.2;
  append-only-spine.md; eligibility context-management s6.2).
- **One source of truth = one ALGORITHM, not one call site** - token counter, L2
  rollup core, skill/agent gate, `context_manifest`. Build once, before the 2nd
  consumer. The G1 jail and F6 plugin/MCP tools EXTEND the one gate - never a
  second gate (engineering-lessons s4.2).
- **JS/Python boundary is sacred** - render is a dumb projection behind `window.*`
  + `QWebChannel`. No TS port; logic stays Python-side.
- **Bounded-DOM** - after a fold, no `in_context=0` node in `#chat`; removals
  store-resolved, never inferred from flat DOM.
- **No store/compute on the GUI thread** - panels are projections fed by queued
  signals; CPU/IO off-thread (`_StoreScanThread` & siblings).
- Top-level Qt slots: try/except that LOGS, never swallows. DOM container id ==
  `tool_call_id`, not `event_id`. Proxy repaint via `setData(idx, state,
  CheckStateRole)` with the change handler LIVE.
- **Extract by writing a NEW file, not splicing.** A pure layer takes plain
  RELATIVE path strings/sets, never a Qt item or `project_path`
  (engineering-lessons s5.3, s6.5).

---

## 7. COMMITS & RECOVERY (HARD)

COMMIT between batches, before any further patch on the same file. Never stack 3+
unpatched edits on one big file - a later probe-revert rolls past the working fixes.
Stacked-`.bak` corruption -> `git stash` to clean HEAD, verify the app runs, rebuild
in small committed steps (engineering-lessons s4.4). `.bak`s write to `docs/.bak/`
(gitignored) - never pollute the tree or a grep.

---

## 8. SCOPE (HARD)

During a bug, stabilize the critical path ONLY; LOG unrelated debt to ROADMAP s9 (or
the `tasks` table when it exists). Propose the deeper fix; zero band-aids.

---

## 9. USER INBOX - `USER_TODO.md` (HARD)

The human's space for todos/ideas dropped between sessions. Contract:
- Read it every session (part of s0).
- **Agent never edits or deletes an item.** It may ACT (turn a thought into a s8/s9
  item or a patch) but does not strike, reword, or remove the text.
- On acting, REPORT it in the baton (`ACTED ON USER_TODO`) and leave the item; **the
  human deletes it.** A full inbox reset = the human's call; the old list archives
  verbatim to `docs/legacy/USER_TODO_<date>.md`.
- Mirrors the spine ethic (s6): the system never destroys the user's input; only
  the user removes their own.

---

## 10. CHECKOUT RITUAL (HARD)

Leave the next session a verifiable state. Every checkout artifact is a CLAIM
re-checked by s11. Every checkout heredoc prints its s1.3 confirmation. Five
artifacts, in order:

1. **Patch-log block** -> append to `patches/README_patches.md` in the s11 format
   (heredoc + `✅ APPENDED` echo with block/line counts).
2. **Roadmap update** -> amend `ROADMAP_V11.md` in place (merge-patch: short ASCII
   anchors, `.bak`-guarded, idempotent, dry-run-first):
   - SHIPPED s8 item -> out of s8, into s4 DONE as ONE line + patch ref. **Delete
     the spent build-spec** (not archived - code + patch log preserve it; s10.3).
   - grow s8 with the next item's detail; update s9 (clear done, add new debt);
   - bump the s3 concept-ledger row for any concept touched (s10.2).
3. **Baton** -> write a NEW `docs/FOLLOWUP_<NNN>_<slug>.md` in the s12 format
   (heredoc): NNN = highest number in `docs/legacy/followups/` + 1, zero-padded to
   3; slug = short kebab-case frontier name. In the SAME fence, MOVE the previous
   baton to `docs/legacy/followups/` and echo both actions (s1.3). Exactly ONE
   `FOLLOWUP_*.md` lives in `docs/` - s11 asserts it.
4. **Preset** -> the <=4 files the next session opens; named in the baton (s13).
5. **Commit message** -> ALWAYS hand the human a ready-to-run line, in a fenced
   block: `./session_start.sh "<msg>"`. Never make the human write it. The message
   names the frontier touched + the patch range.
6. **READ_FIRST self-evaluation (added 2026-06-11).** Ask at every checkout:
   did this session surface a workflow rule, trap, or agreement gap worth a
   line in THIS file? Yes -> merge-patch it now (a one-liner in the right
   section + a s14 scar if it cost real time). No -> say "READ_FIRST: nothing
   owed" in the reply. This file is on the same staleness clock as the
   concept docs (s10.2).

### 10.1 Roadmap-merge gotcha
`ROADMAP_V11.md` is a LIVE doc edited mid-phase by merge-patch, NOT a rewrite.
Rewrite is the version-bump only (s10.3). V11+ docs are ASCII-only - keep them that
way; anchor on short substrings regardless.

### 10.2 Concept-doc sync (same checkout)
A lagging concept doc is a lie. **A concept greped during onboarding is a prime
staleness suspect.** For each greped concept: *did this session change its reality?*
**Yes** -> amend it now (header-card Status / Code-anchors / Patches + the relevant
`##` section), stamp its last-verified patch. **No** -> bump only the stamp. The s3
ledger surfaces the signal.

### 10.3 Version-bump (V11 -> V12) - PHASE BOUNDARY ONLY
Only when a whole phase is complete AND the file is heavy (~900+ lines), OR at a
genuine direction-setting restructure the human calls for (the V10->V11 precedent:
new phase + pruned debt + new constitution entries). Freeze current `ROADMAP_V11.md`
VERBATIM -> `docs/legacy/roadmaps/ROADMAP_V11.md` (the frozen snapshot IS the
history). Write the compressed successor as the new active `docs/` file, as an
ARTIFACT (s1). Spent specs aren't migrated - they're already verbatim in the frozen
snapshot, free. Update this file's version references in the same checkout.

---

## 11. PATCH-LOG FORMAT (locked, greppable)

Append to `patches/README_patches.md` EXACTLY this shape - line-initial
uppercase-colon tags so `grep "^ROOT:"` / `^GOTCHA:` / `^LESSON:` scan the whole log:

```
## <YYYY-MM-DD> - patches <N..M> (<theme>)

### <N> - <title>
ROOT:   <actual cause, one line>
FIX:    <what the patch did>
ANCHOR: <short ASCII substring(s) used>
SMOKE:  <post-apply assert the human ran>
GOTCHA: <trap - omit line if none>
LESSON: <distilled rule - omit line if none>

### NOT done (deliberate)
- <deferred> -> <where logged: ROADMAP s8 / s9>
```

Omit `GOTCHA:`/`LESSON:` when empty; don't write "none".

---

## 12. BATON FORMAT (locked handoff)

First thing the next session reads, last thing this session writes. A standalone
`docs/FOLLOWUP_<NNN>_<slug>.md`; the superseded baton moves to
`docs/legacy/followups/` in the same fence (s10 step 3). A CLAIM - s11 overrides it.
Exact shape:

```
## CHECKOUT <N..M> - <YYYY-MM-DD> - <frontier name>
FOLLOWUP_ID: <NNN_slug>   PREV: <NNN_slug of predecessor>
BATON IS A CLAIM. Run ./session_start.sh (s11) FIRST.
s11 contradicts this -> s11 WINS; fix this baton before building.

STATUS:    <phase; what closed; what's now frontier>
FRONTIER:  <topmost unbuilt ROADMAP s8 item, stated>
DECISIONS OWED: <scope/UX/naming Qs, or "none">
START:     ./session_start.sh -> paste full output
GREPS TO PROPOSE:
           <labeled grep block to run>
CONCEPTS TO GREP:
           <which concepts/*.md + s-refs this frontier touches>
PATCH-LOG RANGE:
           README_patches <blocks N..M>
PRESET (<=4 files):
           <minimal open set; rest by grep>
DO-NOT:    <per-task traps - "RISKY, own runway" flags>
ACTED ON USER_TODO:
           <items acted on, or "none">
```

`ls docs/legacy/followups/` + the live `docs/FOLLOWUP_*.md` -> the full chain,
oldest first by NNN; `PREV:` makes it walkable without ls.

---

## 13. PRESETS

The MINIMAL set the next session opens - 2-4 files. Everything else by grep; the
baton names the grep targets that replace a fatter preset. A fat preset defeats the
point.

---

## 14. SCARS (one-liners; full rationale -> engineering-lessons.md - read before
unfamiliar code)

- Probe after one failed fix; the store is truth, not memory; the assembled view
  lies (s2.2, s4.1).
- A "VERIFIED" claim is a CLAIM until seen on disk - hence s11 every session (s5.5).
- A bare `except: pass` hid a crash two rounds - log the traceback (s5.2).
- `cat -A` before anchoring; short ASCII substrings; a stray tag after `EOF` drops
  the command silently (s5.8).
- A SILENT mutation looks identical to a dropped one - every mutating command
  echoes file + action + a countable fact (s1.3).
- Stacked-`.bak` corruption -> `git stash` to clean HEAD, rebuild small (s4.4).
- Missing test plugin = silently inert guard (`pytest-qt`).
- Verbatim-extraction breaks CALL resolution while passing IMPORT resolution -
  always invoke + assert the moved fn's invariant (the 335/336 class).
- Code inserted by a "first import-like line" heuristic can land INSIDE a module
  docstring: valid AST, greppable, inert. Anchor insertions on real statements;
  verify imports by ast-node walk, not grep (the 403b class).
- An invoke-assert that exercises the wrong branch is blind - hit the branch that
  uses the moved dependency (the 404 lesson).
- Never pipe an interactive script through grep - the hidden prompt looks like a
  hang.
- A merge-patch ABORTING on rerun with anchors-x0 usually means ALREADY APPLIED -
  the idempotency guard working, not a failure; check the file before re-anchoring.
- A probe that queries through the SAME filter as the broken consumer proves
  nothing - PROBE488 filtered by path like the panel and measured the wrong
  row. Ground-truth queries drop the consumer's WHERE clauses (489).
- A multi-line anchor that is a prefix-SUBSTRING of a deeper-indented twin
  still counts as a match - cat -A the EXACT block (incl. every leading
  space) before anchoring nested except/try handlers (490, twice).
- re.sub replacement strings process backslash escapes - patching a patch
  via re.sub turned \n escapes into real newlines (490). Use a lambda repl
  or plain str.replace; better: never patch the patch twice (s4a - second
  failure means rewrite the block from ground truth).
- Perceived settle time != measured handler time - deferred worker callbacks
  and second rebuilds land AFTER the probe returns; stamp the whole chain or
  count rebuild ORIGINS (the 519 lesson; 513's "start here" note paid off).
- Never innerText-write a header that hosts children - opacity:0 child text is
  innerText-VISIBLE and gets baked in as stacked rows; carets are CSS ::before
  state, never text surgery (522).
- Never sed a multi-line statement (JS console.log spanned lines; broke the
  view twice). Restore from git, remove line-based via python (528 session).
- Before designing a push/update mechanism, grep patches/README_patches.md
  for prior art - markToolEvicted existed since 175 (528 session).
- HARD: NEVER ship checkout artifacts in the same reply as an unverified
  patch - patch, verify live, THEN checkout (2026-06-13, user-flagged).
- A probe that prints its VERDICT after a failed transport (connection
  refused) is worse than no probe - gate verdicts on measurement success.
- A patch heredoc that defines main() but never calls it dry-runs SILENTLY -
  no output = suspect the missing __main__ guard first.
- Verdict glyphs embedded in a heredoc-carried BODY string need single
  escapes; double-escaped \\u prints literally (484).

- A red --dry-run/verify verdict must NEVER auto-proceed to the apply line - READ the
  verdict first; a FALSE-ALARM red is still a stop, not a proceed (rldeck 147).
- A verify/check grep that matches a COMMENT or doc line lies exactly like an assembled
  view - grep the CALL/symbol (e.g. localStorage\.(get|set)Item), not the bare word (rldeck 097).
- A no-ref / delete-check grep filtered by MATCHED-FILE path can't tell two same-named
  files apart - filter by the RESOLVED import target, not where the match was found (rldeck 147).
- Grep a symbol's DECLARATION before ADDING one - 'is X defined / what is it called' is a
  grep, not a guess (extends s4a to any new const/setter/name).
- A probe/curl that SUCCEEDS does not exonerate a UI action the human reported - reproduce
  THAT exact path (the button/panel), not an equivalent call (rldeck 055-057, ~8 rounds).
- A smoke that INSTANTIATES a class must use its REAL constructor signature - grep
  `def __init__` before writing `Cls()` in a smoke.
- Recon/probe blocks run via `bash <<'EOF' ... EOF` over stdin (single paste), NEVER
  `cat > /tmp/x.sh` then run it - a scratch script breaks auto-send terminals and orphans
  a file; only `patches/NN.py` is ever written to disk.
- No `\` line-continuations in any delivered block - a continuation breaks when the block
  is pasted as one line.
- git on a fresh/moved tree: set `safe.directory` + user.email/name before any git command
  ('dubious ownership' / 'author identity unknown'); and `git add -A` AFTER `git rm --cached`
  re-adds the file - gitignore first, rm --cached second, commit third, no trailing add.
- (ported from rldeck, 2026-06-24)

- A wholesale directory MOVE (e.g. core -> agentcore/) must ALSO rewrite the package's
  INTERNAL self-imports - a module that imports its siblings by the OLD fully-qualified
  path relocates UNREWRITTEN and fails at IMPORT time, not at move time. Rewrite scope =
  consumers OUTSIDE the moved dir AND self-refs INSIDE it; grep the moved dir for the old
  package path after the move, before declaring it done (572->573).
- git's default pager (less) on a verify/diff step makes session_start LOOK hung at a `:`
  prompt - it is waiting, not frozen; `q` continues. Set `git config core.pager cat` for
  scripted runs (the s2 'never pipe interactive through grep' scar, pager edition).

## 15. Addendum

After writing a patch always show a compacted short list of things that have changed
within the UI or the behavior of the app so the user can check the outcome of the
patch. If it is code logic only, just tell in one or two sentences what has changed.

Settings Path is `ui_qt/components/settings.py`, not `ui_qt/settings.py`.




## 16. MACHINE FACTS + SESSION SCARS (added 2026-06-10, patches 423-444)

Machine facts (stop asking):
- App config dir = `~/.config/dev_center/`: `models/*.yaml` (model cards),
  `logs/` (llama-server.log, G2 redaction target), `settings.json`,
  `tokenizers/`, `projects.json`. llama.cpp build lives outside the repo
  (work_dir in the model YAML); --log-file is INJECTED at launch, never
  written into the user's YAML.

Scars:
- The shared/__init__ singletons construct at IMPORT time, pre-QApplication:
  a QTimer created there never fires (silent). Lazy-start via an ensure_*()
  called from the GUI side.
- An app-GLOBAL event filter installed during widget construction segfaults
  (QWebEngine). Scope filters to a widget tree; arm post-construction
  (singleShot(0) flag).
- QT_FLUSH_PAINT=1 segfaults this app (QWebEngine compositor) - paint-event
  logger probe instead.
- Visibility flips in a scroll area: layout completes via a POSTED
  LayoutRequest. setUpdatesEnabled(False) -> mutate -> re-enable via
  singleShot(0), NEVER a sync update() (paints squeezed intermediate
  geometry - the 442 trace ghost).
- Qt wheel guard: WheelFocus lets the wheel grab focus; Enter lands on
  viewports not widgets. Pattern = click-to-engage + forward event.clone()
  to the enclosing scroll area; StrongFocus on install.
- Closable panes vs app-lifetime singletons: guard slots with try/except
  RuntimeError + self-disconnect (libshiboken deleted-C++-object).
- NEW RULE (HARD): a new pure-layer module ships WITH a headless pytest in
  tests/ (test_sandbox_policy.py is the template).
- Fixes-by-memory of own recent patches still drift (428 anchor miss):
  re-grep anchors even for code Claude itself wrote this session.
- NEW RULE (HARD, patch467 - the third reminder this session): every new
  stateful UI element (sort order, selection, splitter sizes, collapse,
  toggle, active tab) ships WITH persistence in the SAME patch - saved to
  app_config.settings on change, restored in __init__. The settings home is
  `controller.window.app_config.settings` (+ best-effort .save()); the
  pattern template is skill_store sort/selection (464/467). No naked UI
  state.

- A perceived freeze can be SIX independent 150-200ms GUI-thread consumers
  stacked; the watchdog is blind under 150ms. After the SECOND failed layer
  guess, escalate to py-spy (sudo; pid = run.py child via pstree), not a
  third guess (547-562 hunt: the 66%-of-runtime tokenizer hotspot hid
  behind five smaller real causes).
- Pollers saturate the loop invisibly: fast handlers + laggy queued signals
  = audit QTimer intervals first (a 192ms tick at 500ms = 40% of the loop).
- Anything derived from append-only-immutable rows is memoizable at the
  CHOKEPOINT (tokenizer.count_text 562), not per consumer; per-call
  schema-ensure/connect work runs once per process (553).
- A worktree pytest run against RELATIVE state (.dev_center) tests an empty
  universe: pre-553 code silently created a fresh DB there (trivial pass),
  pre-565 code crashed on mkdir (instant fail). Compare baselines by running
  PYTHONPATH=<worktree>/src from the MAIN repo - same data, different code.
- An ensure-once refactor must be smoked against a path that does NOT exist
  yet; the existing-path smoke exercises only the dependency-free branch
  (the 565 regression; the 404 class).
