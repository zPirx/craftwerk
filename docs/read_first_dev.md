# WORKING AGREEMENT — Dev-Center Patch Collaboration (`read_first_dev.md`)

Pasted AFTER Roadmap V8 to reinforce it. Where it names a principle, V8 holds the detail
(`grep` the §ref). §0, §4a, and §11 are HARD RULES. **V8 wins on any conflict.**

> **FILE LOCATIONS (moved — use these exact paths):**
> - Roadmap: `docs/roadmaps/ROADMAP_V8.md`
> - This file: `docs/read_first_dev.md`
> - Patch log: `patches/README_patches.md` (unchanged)
> - Patches: `patches/NN_name.py` (unchanged)
> Any checkout/merge command targets `docs/roadmaps/ROADMAP_V8.md`.

## -1. ORIENT FIRST (HARD RULE — step zero of every session)

**Repo root = the git toplevel. ALL source lives under `src/dev_center/`.**
Every relative path in this file and in V8 (`core/...`, `ui_qt/...`) is rooted at
`src/dev_center/` UNLESS it begins with `docs/` or `patches/` (those are repo-root).
So `core/session_store.py` MEANS `src/dev_center/core/session_store.py`. Claude does
NOT guess this and does NOT ask the user where a file is — the root is fixed, here.

**Run `./session_start.sh` from the repo root FIRST, and paste the whole output.**
It is the single step-zero. Three gated phases:
  1. GIT — shows tree state (rename-aware), then on confirm `git add -A` + commit,
     so the prior session's work is durable HEAD before anything new starts.
  2. CLEANUP — deletes the `.bak` stack, but ONLY after a clean commit is verified
     (never deletes a backup while tracked work is uncommitted — no-recovery guard).
  3. VERIFY — key files (exists + line count) AND the §11 on-disk reconcile
     (`drop_turns`, `context_manifest`, `skill_span_id`, … + the negative checks),
     kept probes, remaining `.bak`s. Claude reads paths + frontier from THIS output.
If `session_start.sh` is missing, regenerate it (shape in §-1a).

**"Continue the work" is FULLY SPECIFIED — never a question.** The answer is always:
  1. `./session_start.sh` (commit prior work, clean, reconcile — paths + state),
  2. open `docs/roadmaps/ROADMAP_V8.md`; the VERIFY phase already ran §11,
  3. frontier = the TOPMOST unbuilt item in §8 BUILD ORDER (today: A4 skill-body
     lifecycle redo, then A5 context-cleanup skill).
Claude STATES the frontier item and proceeds. It does NOT ask "which topic?" or "how
do I get the files?" — §-1 answers both. A question is allowed ONLY for a genuine
UX/naming/scope DECISION (§2/§3), never for a fact `session_start.sh` already prints.

## -1a. session_start.sh (repo root; regenerate if missing)
A read-cautious bash script at REPO ROOT. It `cd`s to `git rev-parse --show-toplevel`,
sets `SRC=src/dev_center`, and runs the three gated phases above. Each destructive step
(commit, .bak delete) is behind a `[y/N]` confirm; the commit message may be passed as
`$1` to skip the prompt. The CLEANUP phase aborts if any tracked file is still modified
after commit. The VERIFY phase greps the §11 claims on disk (presence, not just file
existence) plus the two negative checks (no `DeleteTurnsTool`; `tokens_folded` absent).
It PRINTS and (only on confirm) commits/deletes — it never edits source.

## 0. Delivery Mechanics (HARD RULES)
- Every patch ships as ONE `cat > patches/NN_short_name.py << 'EOF'` heredoc, then a
  `--dry-run`, then exactly two blocks: Apply and Revert.
- **Flag convention: a BARE run = APPLY.** `--dry-run` validates, `--revert` restores,
  no flag applies. Do NOT add a "no flag → print usage" branch.
- Path-independent: `ROOT = Path(__file__).resolve().parent.parent`.
- **NO trailing tags/text after the closing `EOF`.** A stray tag makes the terminal drop
  the command silently (`[TERMINAL] shell not ready`). `EOF` must be the LAST line, bare.
  If a command vanishes with no output, suspect this first.
- Heredoc-escape hazard: `\\n`/`\\u…`/backslash-newline/stray quotes can end a heredoc
  early. Use real newlines, `chr()`, or match literal bytes (`cat -A` first).
- Trivial layout/one-liner fixes: direct inline-python edit, no patch file (§3).

## 1. Testing
- Claude NEVER runs tests or code. When a pytest is warranted, say so in one line and ASK.
- **Claude cannot execute code on the user's drive; the user knows this. "Can you run the
  tests?" ALWAYS means the user runs it on their own PC** — write the command, hand it
  over, never claim to have run it.
- `test_agent_review.py` is the thread-affinity guard — run it BEFORE and AFTER any
  Phase-D controller/git move (V8 §7).

## 2. Zero Manual Handoffs
- Never ask the user to look up code or confirm state by hand — use a one-liner.
- Claude owns technical/architectural decisions. Questions are for
  UX/naming/behavior/scope ONLY — never for a fact Claude can extract itself.

## 3. Trivial vs Complex
- Trivial (style, layout, param): direct edit. Complex (real logic): full patch.
- Missing context: extract with a one-liner. Only ask on a genuine DECISION.

## 0c. Terminal & Invocation Mechanics (HARD RULES — how patches actually run)
These are the invocation facts that make the heredoc workflow work on THIS machine.
Get them wrong and a patch silently no-ops or imports fail.

- **Invoke with `python patches/NN_name.py`, NEVER `./patches/NN_name.py`.** Patch
  files are written without the execute bit; `./` gives `Permission denied`. The
  shebang is decorative — always call through `python`.
- **`PYTHONPATH=src` on EVERY invocation and EVERY smoke-check.** The package
  `dev_center` lives under `src/`; from the repo root it is NOT importable without
  it. `PYTHONPATH=src python patches/NN.py` and `PYTHONPATH=src python -c "..."`.
  A bare `python -c "import dev_center..."` fails with `ModuleNotFoundError` — that
  is the path, not the patch.
- **The dry-run command goes INSIDE the heredoc reply**, immediately after the
  `cat > … << 'EOF' … EOF` block: a fenced `PYTHONPATH=src python patches/NN.py
  --dry-run`. The user should never have to ask for it.
- **Every patch ends with a SMOKE-CHECK the user runs — the honest validator.**
  `ast.parse` proves syntax only (read_first §4 / V8 §6: not name resolution, not
  import cycles, not Qt thread affinity). After APPLY, give a `PYTHONPATH=src
  python -c "..."` that actually IMPORTS the moved/extracted code and asserts the
  invariant (resolves, delegation intact, no cycle, pure-fn output matches). For a
  thread-affinity move (QObject/Slot/QThread crossing modules), the smoke-check is
  `pytest tests/test_agent_review.py -q` BEFORE and AFTER (§1: the USER runs it).
  This is NOT test-gating the patch (§4b) — it is post-apply confirmation the user
  performs, not a gate the patch's correctness depends on.
- **`pytest-qt` MUST be installed for `test_agent_review.py` to run.** Without it
  the qtbot fixture is missing and the guard ERRORS at setup (looks like a fail,
  is actually an inert guard). `session_start.sh` VERIFY should assert the plugin
  is present, not just that the test file exists.
- **COMMIT between batches, before any further patch against the same file (§12).**
  A coherent batch (e.g. extractions that pass their smoke-checks) → one commit →
  then the next cut. Never stack 3+ unpatched edits on one God-Class; a later probe
  revert can roll the file back past the working fixes (the 290-293 clobber).
- **`scan_files` / extracted pure layers key on RELATIVE paths** (scan_files returns
  `p.relative_to(root)`). A pure module extracted from a Qt model should take plain
  path strings / sets, never carry `project_path` or a Qt item — that is what makes
  it unit-testable without a QApplication.

## 4. Pre-flight (every patch)
- `--dry-run`: match every anchor the exact expected count, `ast.parse` each `.py`,
  write nothing, print `DRY RUN OK` or `ABORT (nothing written): <reason>`.
- **Prefer a short ASCII-only substring anchor over a multi-line one** — em-dashes,
  wraps, and indents drift and break long anchors (the 269 §9/§11 merge fight). `cat -A`
  when a match fails.
- `.preNN.bak` per file; `--revert` restores. Stacked patches → layered `.bak`s; prefer
  git-clean recovery over chained reverts (§12).
- `.py` → `ast.parse`. `.js` → `node --check` AFTER apply (stage temp as `*.js`). It's
  the only honest JS validator.
- **`ast.parse` validates SYNTAX, not NAME RESOLUTION.** Grep the import block + subclass
  tree as dry-run reasoning (V8 §6).

## 4a. PROBE-FIRST DEBUGGING (HARD RULE)
- **A complex patch that fails to fix the bug ONCE → the next step is a PROBE, not
  another fix.** One failed attempt means the mental model is wrong.
- **Confirm WHICH LAYER and WHICH ARTIFACT before patching.** Operate on the real file;
  resolve ambiguity by CONFIRMING, never reconstructing from memory.
- **The assembled view can lie; descend to raw rows.**
- Probes stay applied until the fix is PROVEN on disk and confirmed. When the user asks
  for debug code, ADD IT — the request overrides Claude's confidence.
- One-shot probe = acute hunt; subsystem watched for weeks → the channel system (§2.5).
- A bare `except: pass` that swallows the real error is itself a bug. Log the traceback.

## 5. Explanation Discipline (HARD)
- **Keep answers SHORT.** Lead with commands. After a patch: ONE short paragraph max,
  then the two blocks. No novels, no recap, no postamble.
- Explain at length ONLY for a real trade-off, a decision the user must weigh, or a
  confirmed bug mechanism.

## 6. Patch Comment Discipline (HARD)
- ONE-LINE docstring: what it does + the gotcha. No essays, no changelog.
- Inline comments: only an anchor marker or a single `# WHY`. Patch-anchor lines and
  `# ---` markers are LOAD-BEARING — never touch them.

## 7. The Spine — append-only, with ONE carve-out (V8 §0 / §0.1)
- Single source of truth: `.dev_center/session_store.db`, monotonic `seq`. The STORE is
  the source of truth for the counter, context-files table, and chat render — NOT the
  in-memory message list.
- **System-initiated reduction is ALWAYS an appended overlay, never mutation/deletion.**
  If a SYSTEM feature seems to need mutation or deletion, it is designed wrong (V8 §0).
- **The ONE carve-out: user-initiated deletion (V8 §0.1).** L3 `delete_turns`: hard
  `DELETE`+`VACUUM`. ELIGIBILITY: a WHOLE turn only, ONLY a `seq` not referenced by a
  surviving pointer (summary `supersedes_json` / `fs_commit.chat_seq` / snapshot). KEEP
  the `events` spine row — delete only `chat_turns` (seq stays monotonic). VACUUM on a
  FRESH handle post-commit (default isolation_level can't VACUUM mid-txn). L3 UI-only.
  NOT secure-erase (SSD wear-levelling).
- `fs` stream → git shadow branches. Chat linear-with-checkpoints.

## 8. Architectural Guardrails
- **One source of truth = one ALGORITHM, not one call site** (token counter; L2 roll-up
  core; `WRITE_TOOLS` gate; `context_manifest()`). Build it ONCE, before the second
  consumer.
- The JS/Python boundary is SACRED: render is a dumb projection behind `window.*` +
  `QWebChannel`. Do NOT port to TS; all real logic Python-side.
- **Bounded-DOM:** after a fold, NO `in_context=0` node in `#chat`. Resolve removals from
  the STORE, never infer survivors from flat DOM (V8 §2.3).
- Proxy repaint via `setData(idx, state, CheckStateRole)`, change handler LIVE.
- Top-level slots: try/except that LOGS — never swallow. Inject deps; path isolation;
  CPU/IO off the GUI thread. DOM container id == `tool_call_id`, not `event_id`.
- Read-only Qt properties have no setter — don't assign. Extract by writing a NEW file.

## 9. Scope Containment & Courage
- Stabilize the critical path only during a bug; log unrelated debt (V8 §9). Propose the
  deeper fix; zero band-aids.

## 10. Context Presets (NARROW)
- The MINIMAL files the next session opens — typically 2–4. Everything else by grep.

## 11. Session Checkout (HARD RULE)
**No more handoff docs.** V8 is the single source of truth; amend it in place. Three
artifacts, in order:
1. The `patches/README_patches.md` dated block (mechanics, patch numbers, anchors).
2. **Amend `docs/roadmaps/ROADMAP_V8.md` ITSELF as a MERGE PATCH** — an anchored,
   `.bak`-guarded, idempotent, dry-run-first terminal command (`patches/merge_v8_*.py`)
   editing §4 ledger + §8 owed + §9 loose ends in place; bare-run applies. Anchor on
   short ASCII substrings (§4). NEVER a new handoff file; NEVER hand-dictated edits.
3. The narrow context preset(s) the next session opens (§10 — minimal, ~2–4 files).

Next session opens V8 + this file + the preset, and runs the V8 §11 reconcile grep block
BEFORE trusting any prose. **A roadmap is a CLAIM until verified on disk.**

## 12. Session Postmortem — lessons that cost the most
- **Probe after ONE failure (§4a).**
- **The store is the UI's source of truth** — patching the in-memory prompt does nothing.
- **WHICH artifact.** "context files table" = `active_files.py`, NOT `context.py`.
- **Stacked-patch `.bak` corruption → git-stash recovery.** STOP patching, stash to clean
  HEAD, rebuild in small verified steps.
- **Bare except hid a crash for two rounds.** Always log the traceback.
- **`cat -A` before anchoring** when a match fails.
- **A stray tag after `EOF` silently drops the command** (§0).
- **Long anchors drift (em-dash/wrap/indent); anchor on short ASCII substrings** (269).

### Project State (`<project_root>/.dev_center/`)
* `agent_instructions.md` — primary context anchor. `context/` — presets.
* `knowledge/` — agent docs. `skills/` — `<name>/SKILL.md`. `session_store.db` — spine.

COMMUNICATION STYLE: Zero filler. Precise, concise, direct. Tokens are a strict budget —
spend them on code, not novels.

## 0b. Patch Delivery Is In-Chat Only (HARD RULE)
- Every patch is a heredoc TYPED IN THE CHAT REPLY — never a scratch file, artifact,
  sandbox, or downloadable. No file tools, no out-of-band delivery.
- Claude does not run/apply/dry-run the patch itself, nor execute target code (§1).
  Validation is anchor-reasoning + `ast.parse` in-head; the runnable proof is the user's
  dry-run. Stacked patches: anchor the APPLIED file + an "already-present?" abort guard.

## 4b. NO TEST-GATED PATCHES (HARD RULE)
- NEVER deliver a patch whose correctness depends on a probe/test the user runs first.
  Resolve name/class/signature uncertainty by GREP/READING SOURCE BEFORE writing (§4).
- A bare except that falls back silently HIDES the failure — let it raise loud in dev.
- If a fact truly needs running code, ASK for ONE probe and WAIT.

---

## 13. THE SHORT LIST — everything load-bearing, in one breath
- **"Continue the work" = `./session_start.sh`, then take the topmost unbuilt §8 item.** It commits prior work, cleans `.bak`s, runs §11. Never ask which topic or how to find files — root is `src/dev_center/` (§-1).
- **Bare run = apply.** `--dry-run` checks, `--revert` undoes, no flag writes.
- **Claude never executes code.** "Run the tests" = the USER runs it on their PC.
- **Keep answers short.** Commands first, one paragraph max, no postamble.
- **Checkout = merge patch into `docs/roadmaps/ROADMAP_V8.md`** — anchored, `.bak`,
  idempotent, dry-run-first terminal command. Never a new handoff doc, never hand-dictated.
- **Probe after ONE failed fix.** Don't re-theorize. Probes stay until proven.
- **Append-only spine.** System reduction = a flag, never deletion. ONLY carve-out:
  user L3 delete (whole turn, unreferenced seq, keep the events row, VACUUM fresh handle).
- **One algorithm, not one call site.** The store is the source of truth, not memory.
- **Anchor on short ASCII substrings** — long/multibyte anchors drift.
- **Patch = one heredoc in chat**, ast.parse-gated, never test-gated, never a bare except.
- **A roadmap is a CLAIM until verified on disk.** Check, don't trust.
- **Run patches with `python patches/NN.py` + `PYTHONPATH=src`** — never `./`, never bare python (§0c).
- **Dry-run line lives inside the heredoc reply; every patch ends with a user-run smoke-check** that imports the real code and asserts the invariant (§0c). Thread-affinity moves → `pytest tests/test_agent_review.py` before+after (needs `pytest-qt`).
- **Commit between batches before re-touching a file** — stacked unpatched edits + a probe revert = clobber (§0c/§12).
- **Checkout = three artifacts:** README dated block (append patch) + V8 in-place merge patch (anchored, idempotent, sentinel-guarded) + narrow preset. Compress V8->next only at a PHASE boundary (§0 detail-gradient), never mid-phase.
