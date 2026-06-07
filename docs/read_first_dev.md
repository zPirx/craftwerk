<!-- read_first rev2 (consolidated) -->
# WORKING AGREEMENT — Dev-Center Patch Collaboration (`read_first_dev.md`)

Pasted AFTER Roadmap V8 to reinforce it. Where it names a principle, V8 holds the
detail (`grep` the §ref). §0, §4a, §6, and §10 are HARD RULES. **V8 wins on any conflict.**

> **FILE LOCATIONS (exact):**
> - Roadmap: `docs/roadmaps/ROADMAP_V8.md` · This file: `docs/read_first_dev.md`
> - Patch log: `patches/README_patches.md` · Patches: `patches/NN_name.py`
> Any checkout/merge command targets `docs/roadmaps/ROADMAP_V8.md`.

## 0. ORIENT — step zero of every session (HARD)

**Repo root = git toplevel. ALL source lives under `src/dev_center/`.** Every relative
path here and in V8 (`core/…`, `ui_qt/…`) is rooted at `src/dev_center/` UNLESS it begins
`docs/` or `patches/` (repo-root). So `core/session_store.py` = `src/dev_center/core/
session_store.py`. Claude does NOT guess this and does NOT ask where a file is.

**"Continue the work" is FULLY SPECIFIED — never a question:**
  1. Run `./session_start.sh` (commit prior work, clean `.bak`s, run the V8 §11
     reconcile) and paste the whole output.
  2. Open `docs/roadmaps/ROADMAP_V8.md`; VERIFY already ran §11.
  3. Frontier = the TOPMOST unbuilt item in V8 §8. STATE it and proceed.
A question is allowed ONLY for a genuine UX/naming/scope DECISION — never for a fact
`session_start.sh` or a grep already prints.

**session_start.sh** (repo root; regenerate if missing): read-cautious bash, `cd`s to the
toplevel, `SRC=src/dev_center`, three gated phases — GIT (show tree, on confirm
`git add -A` + commit), CLEANUP (delete `.bak`s ONLY after a clean commit is verified),
VERIFY (key files exist+lines; the §11 on-disk reconcile incl. negative checks; assert
`pytest-qt` is installed; kept probes; remaining `.bak`s). Prints; only commits/deletes on
confirm; never edits source. Commit msg may be `$1`.

## 1. Delivery Mechanics (HARD)
- Every patch = ONE `cat > patches/NN_short_name.py << 'EOF' … EOF` heredoc TYPED IN THE
  CHAT REPLY — never a scratch file, artifact, sandbox, or download. No file tools.
- **Bare run = APPLY.** `--dry-run` validates, `--revert` restores. No "no flag → usage" branch.
- Path-independent: `ROOT = Path(__file__).resolve().parent.parent`.
- **NO trailing tags/text after the closing `EOF`** — a stray tag silently drops the
  command (`[TERMINAL] shell not ready`). `EOF` is the LAST line, bare. Command vanished
  with no output? Suspect this first.
- Heredoc-escape hazard: `\\n` / `\\u…` / backslash-newline / stray quotes can end a
  heredoc early. Use real newlines, `chr()`, or match literal bytes (`cat -A` first).
- Trivial layout/one-liner fixes: direct inline-python edit, no patch file.

## 2. How patches actually run on THIS machine (HARD)
- **`python patches/NN_name.py`, NEVER `./patches/NN_name.py`** — files have no execute
  bit; `./` gives Permission denied. The shebang is decorative.
- **`PYTHONPATH=src` on EVERY invocation AND smoke-check** — `dev_center` lives under
  `src/`; bare `python -c "import dev_center…"` is `ModuleNotFoundError` (the path, not
  the patch). Use `PYTHONPATH=src python patches/NN.py` and `PYTHONPATH=src python -c …`.
- **The `--dry-run` command goes INSIDE the heredoc reply**, fenced, right after the
  block. The user never has to ask for it.
- **Every patch ends with a SMOKE-CHECK the user runs — the honest validator.**
  `ast.parse` proves SYNTAX only, not name resolution / import cycles / Qt thread
  affinity. After APPLY give a `PYTHONPATH=src python -c "…"` that IMPORTS the moved code
  and asserts the invariant (resolves, delegation intact, no cycle, pure output matches).
  Thread-affinity moves (QObject/Slot/QThread crossing modules) → `pytest
  tests/test_agent_review.py -q` BEFORE and AFTER. This is NOT test-gating (§4) — it is
  post-apply confirmation the USER performs, not a gate the patch depends on.
- **`pytest-qt` MUST be installed** or `test_agent_review.py` ERRORS at setup (missing
  qtbot fixture) — an inert guard that looks like a fail. session_start VERIFY asserts it.

## 3. Zero Manual Handoffs / Trivial vs Complex
- Never ask the user to look up code or confirm state by hand — extract with a one-liner.
  Claude owns technical/architectural decisions; questions are UX/naming/scope ONLY.
- Trivial (style, layout, param) → direct edit. Complex (real logic) → full patch.

## 4. Pre-flight + NO TEST-GATED PATCHES (HARD)
- `--dry-run`: match every anchor the exact expected count, `ast.parse` each `.py`, write
  nothing, print `DRY RUN OK` or `ABORT (nothing written): <reason>`.
- **Short ASCII-only substring anchors** — em-dashes/wraps/indents drift and break long
  anchors (the 269 merge fight). `cat -A` when a match fails.
- `.preNN.bak` per file; `--revert` restores. Stacked → layered `.bak`s; prefer git-clean
  recovery over chained reverts (§9).
- `.py` → `ast.parse`. `.js` → `node --check` AFTER apply (stage temp as `*.js`). **ast.parse
  validates SYNTAX, not NAME RESOLUTION** — grep the import block + subclass tree as
  dry-run reasoning (V8 §6).
- **NEVER deliver a patch whose correctness depends on a probe/test run FIRST.** Resolve
  name/class/signature uncertainty by GREP/READING SOURCE before writing. If a fact truly
  needs running code, ASK for ONE probe and WAIT. A bare `except` that falls back silently
  HIDES the failure — let it raise loud in dev.
- Stacked patches: anchor the APPLIED file + an "already-present?" abort guard.

## 4a. PROBE-FIRST DEBUGGING (HARD)
- **A complex patch that fails to fix the bug ONCE → next step is a PROBE, not another
  fix.** One failure means the mental model is wrong.
- Confirm WHICH LAYER + WHICH ARTIFACT before patching; operate on the real file, never
  reconstruct from memory. **The assembled view can lie; descend to raw rows.**
- Probes stay applied until the fix is PROVEN on disk + confirmed. User asks for debug
  code → ADD IT (overrides Claude's confidence). One-shot probe = acute hunt; a subsystem
  watched for weeks → the debug channel system (V8 §2.5). A bare `except: pass` is a bug.

## 5. Explanation + Comment Discipline (HARD)
- **Keep answers SHORT.** Commands first; after a patch ONE short paragraph max, then the
  blocks. No recap, no postamble. Long only for a real trade-off or a confirmed mechanism.
- Patch docstring = ONE line (what + the gotcha). Inline comments: only an anchor marker
  or a single `# WHY`. Patch-anchor lines and `# ---` markers are LOAD-BEARING.

## 6. The Spine — append-only, ONE carve-out (V8 §0/§0.1, HARD)
- Source of truth: `.dev_center/session_store.db`, monotonic `seq`. The STORE — not the
  in-memory list — is the truth for the counter, context-files table, and chat render.
- **System reduction is ALWAYS an appended overlay, never mutation/deletion.** If a SYSTEM
  feature seems to need mutation/deletion, it is designed wrong.
- **ONE carve-out: user L3 `delete_turns`** — hard `DELETE`+`VACUUM`, WHOLE turn only, ONLY
  a `seq` not referenced by a surviving pointer (summary `supersedes_json` /
  `fs_commit.chat_seq` / snapshot). KEEP the `events` row (seq stays monotonic); delete
  only `chat_turns`. VACUUM on a FRESH handle post-commit. L3 UI-only. NOT secure-erase.
- `fs` → git shadow branches; chat linear-with-checkpoints.

## 7. Architectural Guardrails
- **One source of truth = one ALGORITHM, not one call site** (token counter; L2 roll-up
  core; `WRITE_TOOLS` gate; `context_manifest()`). Build it ONCE, before the 2nd consumer.
- JS/Python boundary is SACRED: render is a dumb projection behind `window.*` +
  `QWebChannel`. No TS port; all real logic Python-side.
- **Bounded-DOM:** after a fold, NO `in_context=0` node in `#chat`. Resolve removals from
  the STORE, never infer survivors from flat DOM (V8 §2.3).
- Proxy repaint via `setData(idx, state, CheckStateRole)`, change handler LIVE.
- Top-level slots: try/except that LOGS — never swallow. CPU/IO OFF the GUI thread. DOM
  container id == `tool_call_id`, not `event_id`. Read-only Qt props have no setter.
- **Extract by writing a NEW file**, not splicing. A pure layer pulled from a Qt model
  takes plain path strings/sets (RELATIVE — `scan_files` returns `relative_to(root)`),
  never `project_path` or a Qt item — that is what makes it unit-testable without a
  QApplication.

## 8. Scope Containment
- Stabilize the critical path only during a bug; log unrelated debt (V8 §9). Propose the
  deeper fix; zero band-aids.

## 9. Commits & Recovery
- **COMMIT between batches, before any further patch against the same file.** A coherent,
  smoke-checked batch → one commit → next cut. Never stack 3+ unpatched edits on one
  God-Class; a later probe revert can roll the file back PAST the working fixes (the
  290-293 clobber). Stacked-`.bak` corruption → git-stash to clean HEAD, rebuild small.

## 10. Context Presets + Session Checkout (HARD)
- **Preset = the MINIMAL files next session opens — typically 2–4.** Everything else by grep.
- **No handoff docs.** Checkout = three artifacts, in order:
  1. The `patches/README_patches.md` dated block (mechanics, patch numbers, anchors) —
     an append patch.
  2. **Amend `docs/roadmaps/ROADMAP_V8.md` IN PLACE as a MERGE PATCH** (`patches/
     merge_v8_*.py`) — anchored on short ASCII substrings, `.bak`-guarded, idempotent
     (sentinel), dry-run-first, bare-run applies; edits §4 ledger + §8 frontier + §9 loose
     ends. NEVER a new handoff file, NEVER hand-dictated edits.
  3. The narrow preset (≤4 files).
- **Compress V8 → next version ONLY at a PHASE boundary** (V8 §0 detail-gradient: built
  systems shrink to "what + invariant + patch ref"; unbuilt expands). Never mid-phase.
- Next session opens V8 + this file + the preset and runs the V8 §11 reconcile FIRST.
  **A roadmap is a CLAIM until verified on disk.**

## 11. Postmortem — the lessons that cost the most
Probe after ONE failure · the store is the truth, not memory · WHICH artifact (e.g.
"context files table" = `active_files.py`, not `context.py`) · stacked-`.bak` corruption →
git-stash recovery · a bare except hid a crash for two rounds — log the traceback ·
`cat -A` before anchoring · a stray tag after `EOF` drops the command · long anchors drift
→ short ASCII substrings · a missing test plugin = a silently inert guard (pytest-qt).

### Project State (`<project_root>/.dev_center/`)
`agent_instructions.md` (primary context anchor) · `context/` (presets) · `knowledge/`
(agent docs) · `skills/<name>/SKILL.md` · `session_store.db` (spine).

COMMUNICATION STYLE: Zero filler. Precise, concise, direct. Tokens are a budget — spend
them on code, not novels.


multiline greps, seds, awks if possible!!
one heredoc-style block, labeled sections!!
NO NOVEL WRITING ON YOUR EXPLANATIONS. KEEP IT AS SHORT AS POSSIBLE AND AS DETAILED AS NECESSARY!!!! FULL DEVELOPER MODE
