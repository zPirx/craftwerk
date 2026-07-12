<!-- WORKING AGREEMENT - a project-agnostic starter for LLM-assisted Python development.
     This is a TEMPLATE. Grep "[ADAPT" for every slot a project must fill in with its own
     facts (package layout, test command, backup/commit seam, reconcile script). The RULES
     are universal; the SLOTS are yours. Rules here are the HOW of working; deeper rationale
     for any project belongs in that project's concept/design docs. ASCII-only except the
     s1.2 verdict glyphs inside runtime print strings. Cite sections as `s N`. -->

# READ_FIRST - Working Agreement (template)

The HOW of building with an LLM agent on a Python codebase. Every rule is an imperative
one-liner, meant to be loaded in full each session. Conflicts: project facts win over this
file's examples; workflow rules here win over habit. Fill every `[ADAPT]` before first use.

---

## 0. ORIENT - step zero (HARD)

Repo root = git toplevel. Know your layout before touching a file; never guess a path.
[ADAPT: state your package layout here - e.g. "core = `pkg/`, entry via `pkg.X`; tests in
`tests/`". Doc/patch paths are repo-root; source paths are `<src-root>`-rooted.]

**"Continue the work" is fully specified - never a question:**
1. Run the session-start reconcile [ADAPT: your `session_start` script / command] and paste
   its full output. It commits prior work on confirm, cleans stale backups, and ASSERTS the
   project's claims against disk (s10).
2. Read the single handoff note (the BATON, s12). It is a CLAIM, not authority.
3. Open the plan-of-record doc; confirm the baton's stated frontier against it + the
   reconcile output. **The reconcile contradicts the baton -> the reconcile WINS; the first
   task is to fix the baton.**
4. Read the baton's `CONTEXT REQUIRED` line: if a listed reference/design doc is not in
   context, ASK for it before building. A required doc is a hard precondition. `none` is an
   explicit green light; a BLANK line is a broken baton - treat as "unknown, ask".
5. Read the user-inbox doc (s9). State the frontier. Proceed.

A question is allowed ONLY for a genuine UX/naming/scope decision, or a missing required doc
(step 4) - never for a fact a grep or the reconcile already prints.

**The agent's mid-session notebook (see s9-NOTES).** The AGENT writes findings/insights as
they arise, on its own initiative; at checkout they distribute to durable homes. A note is a
CLAIM until it lands.

---

## 1. DELIVERY (HARD)

- **Code changes / merge-edits** = ONE self-contained patch script typed in the reply (a
  `cat > <patch-file> << 'EOF' ... EOF` heredoc). No scratch files, no out-of-band editors.
- **Full rewrites / NEW standalone docs** = an inline ARTIFACT the human saves. Nothing to
  anchor on -> nothing to merge-patch. Install steps ride alongside as a fenced block.
- **Bare run = APPLY. `--dry-run` validates and writes nothing. `--revert` restores the
  backup.** No "no-flag -> usage" branch.
- Path-independent root: `ROOT = Path(__file__).resolve().parent.parent` (adjust depth to
  where patches live).
- **Nothing after the closing `EOF` except the single dry-run invocation (s1.1)** - a stray
  tag or trailing text can silently drop the whole command. No output? Suspect this first.
- Heredoc-escape hazard: backslashes and stray quotes can close the heredoc early. Use real
  newlines / `chr()` / literal-byte matching; `cat -A` a target region before anchoring.
- Trivial fix (one param, a rename, layout) -> a direct inline `sed`/python one-liner, no
  patch file.

### 1.1 Single-clipboard heredoc (HARD)
The human pastes ONCE and the dry-run auto-runs. Put the dry-run line immediately after the
closing `EOF`, inside the same fence:

```bash
cat > patches/NN_name.py << 'EOF'
#!/usr/bin/env python3
... body ...
EOF
python patches/NN_name.py --dry-run
```

**The dry-run block and the apply+smoke block go in ONE message, back to back** - dry-run
fence, a one-line note on what a green verdict means, then the apply+smoke fence immediately
below. The human reads the verdict; if green the next block is already there to run. Never
split the apply into a follow-up turn.

### 1.2 Verdict symbols (HARD - EVERY mutating command, not only patches)
Final line of each mode, glyph INCLUDED in the print string:
```
print("🔍 DRY RUN OK")
print("✅ APPLIED")
print("↩️ REVERTED")
print("❌ ABORT (nothing written): <reason>")
```
These glyphs live in runtime print strings ONLY, never in doc prose or anchors. A red/❌
verdict NEVER auto-proceeds to apply - READ it; a false-alarm red is still a stop.

### 1.3 Confirmation prints (HARD)
**Every command that MUTATES state must echo the file, the action, and one COUNTABLE fact**
(line count, block count, file list) the human can eyeball. A silent mutation is
indistinguishable from a dropped command.
```bash
echo "✅ APPENDED <file> ($(wc -l < <file>) lines)"
```
The echo can LIE if it counts the wrong thing or runs after a fatal - effect-verify with
`ls`/`git status` in the TARGET, not the echo.

---

## 2. EXECUTION (HARD)

- Run patches as `python patches/NN.py`, never `./patches/NN.py` unless you set the execute
  bit. [ADAPT: your import path - e.g. `PYTHONPATH=<src>` on every invocation and smoke, or
  an installed/`-e` package.]
- **Every patch ends with a SMOKE-CHECK the human runs** - a fenced block that IMPORTS the
  changed code, INVOKES it, and asserts the invariant. `ast.parse` proves syntax only, NOT
  name resolution, import cycles, or runtime.
- **The invoke-assert must exercise the BRANCH that uses the change** - a smoke hitting only
  the unaffected/default/None branch is blind.
- **State runtime preconditions on every runnable block:** what must be running (app up /
  app closed / a server up / nothing - headless + stubbed + a tmp copy). Unstated = you
  forgot; ask.
- [ADAPT: your test command, e.g. `pytest -q`; and any plugin that must be installed or the
  test is a silently inert guard.]
- **Never pipe an interactive script through grep/head/tail** - its prompt lands in the pipe
  buffer and the run looks hung. Filter the PASTED output, not the live stream.

### 2.1 SEE BEFORE YOU PATCH
For any observable-behavior question, a live inspection seam beats guess-patch-and-rerun
every time. [ADAPT: your live seam - a REPL, a debug socket, a browser devtools bridge, a
`--debug` mode.] A dead diagnostic makes every fix slow; fix the instrument before writing
another blind patch.

---

## 3. HANDOFFS / TRIVIAL vs COMPLEX (HARD)

Never make the human look up code or confirm state by hand - extract it with a fenced
one-liner. The agent owns technical/architectural calls; questions are UX/naming/scope only
(plus a missing required doc, s0). Trivial -> inline edit. Real logic -> full patch.

---

## 4. PRE-FLIGHT - NO TEST-GATED PATCHES (HARD)

- `--dry-run`: match every anchor its EXACT expected count, `ast.parse` each `.py`, write
  nothing -> `🔍 DRY RUN OK` or `❌ ABORT (nothing written): <reason>`.
- **Short, ASCII-only anchors on real STATEMENTS** - never "the first import-like line" (a
  docstring can contain import-looking text; code inserted into a string literal passes
  ast.parse, matches grep, and does nothing). Verify an import by an ast-node walk, not grep.
- Write a per-file backup; `--revert` restores it. Stacked edits -> prefer git-clean
  recovery over chained reverts (s7).
- `.py` -> `ast.parse` in the gate. Other languages -> their own real validator AFTER apply
  (a Python brace-counter mis-tokenizes most syntaxes).
- **Grep a symbol's DECLARATION before adding or using one** - "is X defined / what is it
  called" is a grep, not a guess. A "names unverified" prose warning gates NOTHING.
- **Never deliver a patch whose correctness needs a probe/test run FIRST.** Resolve
  name/class/signature by grep/read before writing. If a fact truly needs running code, ask
  for ONE probe and WAIT.
- No bare `except: pass` - let it raise, log the traceback. A swallowed failure on a
  persistence path must still surface where the human LOOKS, not only in a log nobody reads.

### 4a. PROBE-FIRST (HARD)
A complex fix that fails ONCE -> the next step is a PROBE, not another fix (one failure =
wrong mental model). THREE failures on one mechanism = the model is wrong, not the tweak
placement - STOP, `git stash` this session's own patches on that file, retest the clean
baseline before any 4th attempt (a bug that "worked before" is first a regression suspect of
your own stack). Confirm WHICH LAYER and WHICH ARTIFACT before patching; the assembled view
can lie - descend to raw state. Probes stay applied until the fix is PROVEN on disk. The
human asking for debug code overrides the agent's confidence.

---

## 5. EXPLANATION + COMMANDS (HARD)

- Keep answers SHORT - commands first, then one paragraph max, then blocks. No recap, no
  postamble; go long only for a real trade-off.
- **EVERY runnable command lives in a fenced ```bash block - no exceptions.** Inline prose
  commands have no copy button and force retyping. One block per copy-paste unit.
- Patch docstring = one line (what + gotcha). Inline comments = an anchor marker or a single
  `# WHY`. Anchor lines and marker comments are LOAD-BEARING - never strip them.
- After every patch: a compacted list of what changed so the human can check the outcome;
  logic-only -> one or two sentences.

---

## 6. GUARDRAILS (enforced; deep rationale -> the project's design docs)

- **One source of truth = one ALGORITHM, not one call site** - build a shared quantity once,
  before the second consumer; two implementations of one value always drift.
- **Gate-not-prompt** - consequential/irreversible edges are enforced by MECHANISM, never by
  asking the agent to behave. Prompt-following is unreliable for dampening; a gate is a
  guarantee, a prompt is a hope.
- **Extract by writing a NEW file behind a stable seam, not by splicing** a mixed-concern
  block in place - deletion takes more than its purpose.
- **The assembled/derived view can lie; the persistent store/raw state is truth.** Any
  counter, panel, or render reads the store; patch the store, not the in-memory copy.
- [ADAPT: your architecture-level invariants that must not regress - e.g. a data model rule,
  a layering boundary, a thread-safety contract. Keep the WHY in a design doc; keep the
  one-line imperative here.]

---

## 7. COMMITS & RECOVERY (HARD)

**COMMIT PER PATCH** - each verified patch gets its OWN commit immediately after its smoke
passes; NO bulk/stacked commits. Themed grouping ONLY when patches are one atomic unit.
Never stack 3+ unpatched edits on one file - a later probe-revert rolls past the working
fixes. [ADAPT: your commit/backup seam - e.g. a plain `git commit`, or a separate
work-tree/backup repo for gitignored docs.]

Stacked-backup corruption -> `git stash` to a clean HEAD, verify the code runs, rebuild in
small committed steps. Revert order is newest-first ONLY, verifying fix-lines survive after
EACH; a batch commit that PURGES backups makes later reverts unrecoverable and lets the
commit message LIE about content.

---

## 8. SCOPE (HARD)

NO now-then-later patches: build the RIGHT home once, never an interim solution with a
logged upgrade path - interim is allowed ONLY when a prerequisite is genuinely missing.
Recommending "(a) now, (b) as the upgrade" is the anti-pattern.

During a bug, stabilize the critical path ONLY; LOG unrelated debt to the plan doc. Propose
the deeper fix; zero band-aids.

---

## 9. USER INBOX + AGENT NOTEBOOK (HARD)

**User inbox** [ADAPT: your file] - the human's todos/ideas dropped between sessions:
- Read it every session (part of s0).
- **The agent never edits or deletes a human item.** It may ACT (turn a thought into a plan
  item or a patch) and REPORT that in the baton, but leaves the text; the human deletes.
- Mirrors the core ethic: the system never destroys the user's input; only the user removes
  their own.

**Agent notebook (NOTES)** [ADAPT: your file] - the agent's OWN mid-session record:
- The AGENT writes here, not the human - important findings, insights after a discussion,
  decisions worth remembering before the durable docs are updated.
- The agent is ATTENTIVE and makes entries on its OWN initiative as they arise; the human
  may prompt an entry too, but the writing is the agent's job.
- At CHECKOUT the agent DISTRIBUTES each item to its durable home, THEN archives the file.
  Nothing retroactive - it is a working notebook, not a log. A note is a CLAIM until it lands.

---

## 10. CHECKOUT RITUAL (HARD)

Leave the next session a verifiable state. **CHECKOUT NEEDS EXPLICIT USER CONFIRMATION - the
agent ASKS and WAITS; a recommendation is not permission.** **CADENCE - never checkout after
a single patch or on a bare "continue" ("continue" means keep building); once 2-3 patches
have shipped, ASK.** Every checkout artifact is a CLAIM re-checked by the reconcile.
**NEVER ship checkout artifacts in the same reply as an unverified patch - patch, verify,
THEN checkout.** Artifacts, in order:

1. **Patch-log block** -> append to the patch log in the locked format (s11).
2. **Plan update** -> amend the plan-of-record in place (merge-patch: short ASCII anchors,
   backup-guarded, idempotent, dry-run-first). Move a shipped item to DONE with a ref; grow
   the next item's detail; update the debt list.
3. **Baton** -> write a NEW handoff note in the s12 format; archive the previous one in the
   same fence.
4. **Required-context decision - BEFORE writing the baton.** Reflect: which reference/design
   docs can the NEXT frontier NOT be built without? The checkout agent just did the work and
   knows best. Write that set into the baton's `CONTEXT REQUIRED` line; the wider grep set
   into `CONTEXT TO GREP`. `none` if truly none - NEVER blank. This bakes the decision in so
   session-start is mechanical.
5. **Preset** -> the <=4 files the next session opens; named in the baton.
6. **Commit line** -> hand the human a ready-to-run command; never make them write it.
7. **This-file self-evaluation.** Did this session surface a workflow rule, trap, or
   agreement gap worth a line here? Yes -> merge-patch it now. No -> say "nothing owed".

### 10.1 Plan-merge is a LIVE edit, not a rewrite
The plan doc is edited mid-phase by merge-patch. A merge-patch aborting on rerun with
anchors-x0 usually means ALREADY APPLIED - the idempotency guard working, not a failure;
check the file before re-anchoring.

### 10.2 Reference-doc sync (same checkout)
A lagging reference doc is a lie. A doc greped during onboarding is a prime staleness
suspect: did this session change its reality? Yes -> amend it now and stamp it. No -> bump
only the stamp.

### 10.3 Version-bump / whole-file restructure - FREEZE THEN FINGERPRINT
A full rewrite ships as an artifact only at a phase boundary or a called-for restructure.
Freeze the current file VERBATIM to an archive path FIRST (the frozen snapshot is the
history and the recovery point). Then DIFF the successor against that baseline by a stable
FINGERPRINT (a distinctive token per hard-won entry - a patch ID, a tag): an entry carrying
a distinct rule must conserve its fingerprint; only intended de-dups may drop. Freeze-first
alone is NOT enough - the diff is what catches a silent drop.

---

## 11. PATCH-LOG FORMAT (locked, greppable)

Append to the patch log EXACTLY this shape - line-initial uppercase-colon tags so
`grep "^ROOT:"` scans the whole log:
```
## <YYYY-MM-DD> - patches <N..M> (<theme>)

### <N> - <title>
ROOT:   <actual cause, one line>
FIX:    <what the patch did>
ANCHOR: <short ASCII substring(s) used>
SMOKE:  <post-apply assert the human ran>
GOTCHA: <trap - omit line if none>
LESSON: <distilled rule - omit line if none>
```
Omit empty tags; don't write "none".

---

## 12. BATON FORMAT (locked handoff)

First thing the next session reads, last thing this one writes. A standalone note; the
superseded one archives in the same fence. A CLAIM - the reconcile overrides it.
```
## CHECKOUT <N..M> - <YYYY-MM-DD> - <frontier name>
BATON IS A CLAIM. Run the reconcile FIRST. It contradicts this -> it WINS; fix the baton.

STATUS:    <phase; what closed; what's now frontier>
FRONTIER:  <topmost unbuilt plan item, stated>
DECISIONS OWED: <scope/UX/naming Qs, or "none">
START:     <the reconcile command> -> paste full output
GREPS TO PROPOSE:  <labeled grep block>
CONTEXT TO GREP:   <which reference/design docs this frontier touches>
CONTEXT REQUIRED:  <docs the frontier CANNOT be built without; asked-for at s0 step 4.
                    "none" if none; NEVER blank>
PATCH-LOG RANGE:   <blocks N..M>
PRESET (<=4 files): <minimal open set; rest by grep>
DO-NOT:            <per-task traps>
ACTED ON USER INBOX: <items acted on, or "none">
```
A negative baton claim (a DO-NOT asserting "X does not work") is itself a CLAIM - re-probe
the RIGHT shape before trusting it.

---

## 13. PRESETS

The MINIMAL set the next session opens - 2-4 files. Everything else by grep; the baton names
the grep targets that replace a fatter preset. A fat preset defeats the point.

---

## 14. SCARS (universal debugging discipline; rationale -> your design docs)

**Anchoring & patches**
- A stray tag after `EOF` drops the command silently; `cat -A` before anchoring; short ASCII
  substrings on real statements.
- Insertion anchors are real STATEMENTS - code inserted into a docstring is valid AST,
  greppable, inert.
- A NEW SYMBOL in patch text (decorator, class, const) has its BINDING grepped in the TARGET
  file before delivery; a "names unverified" note gates nothing.
- Fixes-by-memory of your OWN recent patches still drift - re-grep anchors even for code you
  wrote this session.
- A DUP-SHADOWED definition (two defs, dead + live) makes an in-block anchor match TWICE -
  assert the count and target the LAST (live) occurrence; a single-match anchor aborting is
  correct, not a bug.
- Retired control-flow blocks are replaced WHOLE (the exact block as the anchor), never
  partial-brace surgery; validate the result with the language's real checker.
- Never `sed` a multi-line statement - restore from git and edit line-based in python.
- `re.sub` replacement strings process backslash escapes - use a lambda repl or `str.replace`;
  better, never patch a patch twice (a second failure = rewrite from ground truth).
- No `\` line-continuations in a delivered block - it breaks when pasted as one line.
- Recon/probe blocks run via `bash <<'EOF' ... EOF` over stdin (single paste), never a
  written-then-run scratch script.
- A patch that defines `main()` but never calls it dry-runs SILENTLY - no output = suspect a
  missing `__main__` guard first.
- An insertion whose INSERTED text CONTAINS its own anchor is NOT idempotent - a rerun
  matches inside the prior insertion and STACKS. Guard on a unique inserted MARKER's absence
  first, not anchor count alone.
- An INSERT that CONSUMES its anchor (`replace(anchor, new)`) must reinstate every consumed
  word. Prefer append-not-consume (`replace(anchor, anchor+new)`); anchor-count x1 proves the
  MATCH, NOT that the spliced result reads correctly - READ the bytes back, never trust the
  dry-run verdict alone.
- An ABSOLUTE limit (a hardcoded token/size/count threshold) is a bug on a system whose scale
  differs - derive scaled limits as a FRACTION of the real resolved value, never a baked
  constant.

**Resolution layers (syntax -> import -> call -> runtime)**
- `ast.parse` validates SYNTAX, not NAME RESOLUTION - grep the import block + subclass tree
  as dry-run reasoning.
- `ast.parse` cannot catch an import CYCLE - assert it with an ImportFrom-walk after any base-
  module extraction.
- Verbatim extraction behind a re-export shim breaks CALL resolution while passing IMPORT
  resolution - always INVOKE + assert the moved function's invariant, on the branch that uses
  the moved dependency.
- Verify the BODY of any function whose RETURN VALUE you pass as an argument - a grep hit for
  a key NEAR a name is not that function's contents.
- An ensure-once/idempotent refactor must be smoked against the path that does NOT exist yet -
  the existing-path smoke exercises only the dependency-free branch.

**Store, migrations & derived state**
- The persistent store is rarely the bug - for any "duplicated"/"phantom" symptom, compare
  the derived/render count to the store count FIRST; a read over accreting history must
  dedupe/filter.
- A hand-built payload/dict is a FIELD FILTER - a new field must be added at EVERY hand-copy
  site (the emit AND any reassembly). Grep the reassembly sites when adding data.
- EXISTENCE-CHECK vs CONTENT-CHECK - a migration/guard that skips on "target already EXISTS"
  is WRONG when the target may be an empty stub/shadow; gate on ROWCOUNT/size, drop the empty
  shadow, then migrate.
- A generated artifact embedding absolute PATHS gets a content-check at LOAD, not an
  exists-check - a stale baked path is a silent dead pointer after any move/migration.
- Config/option KEY NAMES are facts - grep the WRITER of a key before probing a dict for it;
  a guessed key fails silently as None.
- A rename sweep's scope is SPELLINGS, not one token - census every spelling before declaring
  it done.
- A directory MOVE must ALSO rewrite the package's INTERNAL self-imports AND `Path(__file__)`
  self-paths - a module importing siblings by the OLD path relocates dead and fails at
  import/runtime.

**Probes & smokes**
- A correct GENERAL RULE can be wrong for the SPECIFIC instance - read the actual code
  before it decides for you. A safety default ("cross-repo / contract-gated / can't
  touch it") is a reason to be CAREFUL, not a verdict: grep the real call sites first -
  a shared consumer with zero references, or a frozen twin, can make an "unsafe" edit
  safe, and the rule-adherence may be masking the real bug. The rule says be careful;
  the code says what is TRUE.
- Probe after one failed fix; the store is truth, not memory; the assembled view lies.
- ASSERT-BLIND CHECKLIST: before shipping a smoke, name the BRANCH it exercises - a smoke
  passing on the dependency-free/None/default branch proves nothing; a doc "verified" without
  an invocation is the same bug in prose.
- A smoke assert reads the VALUE region, not the prompt/prefix/boilerplate around it.
- A smoke that INSTANTIATES a class must use its REAL constructor signature - grep
  `def __init__` first.
- A smoke indexing `out[0]` on a list the function PREPENDS to asserts the stub, not the
  target - filter by role/key, never positional.
- A smoke that accepts the feature's FAILURE OUTPUT as a pass proves nothing - assert the
  VALUE the feature exists to produce.
- A probe that queries through the SAME filter as the broken consumer proves nothing -
  ground-truth queries drop the consumer's WHERE clauses.
- A probe/call that SUCCEEDS does not exonerate a UI action the human reported - reproduce
  THAT exact path, not an equivalent call. A REPEATED "not working" is a SPEC MISMATCH until
  proven a code bug - instrument the handler ENTRY POINT before the 2nd fix.
- A dependency-on-a-live-service assert is flaky - assert the DECISION the feature owns, not a
  downstream round-trip that depends on availability.
- A multi-minute SILENT loop is indistinguishable from a hang - probe liveness before
  killing; long deliverables need progress output.
- NO MANUAL "trigger the natural condition to test X" - force the state via script (read
  state, lower a limit, inject a fixture).
- After ONE wrong-value round on a multi-stage chain, breadcrumb-probe EVERY stage in one
  patch, never fix stages blind.
- A probe's `--revert` restores the PRE-PROBE backup and DESTROYS a fix stacked after it -
  re-apply + re-commit, verify by git status not memory. A probe printing a VERDICT after a
  failed transport is worse than no probe - gate verdicts on measurement success.
- A pure-layer module ships WITH a headless test.

**Git & environment**
- pwd BEFORE any destructive git (filter-repo/reset/force) - a clone-targeted command run on
  the main repo is survivable only if there's no remote.
- git on a fresh/moved tree: set `safe.directory` + user identity before any git command; and
  `git add -A` AFTER `git rm --cached` re-adds the file - gitignore, rm --cached, commit, no
  trailing add.
- A gitignored file reaches a backup ONLY via `git add -f`; confirm it is TRACKED with
  `ls-files` before trusting the checkout - "committed" can be a lie.
- Shell FUNCTIONS defined in an rc file do not exist in a non-interactive (or partially-
  sourced) subshell - "command not found" there is expected; run them in the live shell, or
  inline what they do.
- A wrong-directory heredoc echoes success and the file lands where a later cleanup removes
  it - effect-verify with `ls`/`git status` in the TARGET dir, not the echo.
- The agent never ships a block that is not safe to paste-run verbatim - no placeholders, no
  "do not run yet". EXCEPTION: a value only the human can supply gets an EDIT_ME sentinel + an
  explicit edit instruction, and the verify asserts the sentinel is GONE.
- git's default pager makes a scripted verify LOOK hung at a `:` prompt - set the pager to
  `cat` for scripted runs.

**Checkout & docs**
- NEVER ship checkout artifacts in the same reply as an unverified patch - patch, verify,
  THEN checkout.
- Chained `--revert` over STACKED patches restores a pre-stack snapshot, silently destroying
  later fixes; a backup-purging commit makes reverts unrecoverable. Revert newest-first,
  verify fix-lines survive after EACH, never after a purge.
- A "VERIFIED"/"APPLIED" print is a CLAIM - re-grep the anchor after stacked same-file edits.
- A silent mutation looks identical to a dropped one - every mutating command echoes file +
  action + a countable fact.
- An effect-verify pattern must match ONLY the new state - matching a pattern that also fits
  the OLD state counts the wrong thing as success.
- A residual-check grep that matches ITS OWN patch/note text cries wolf - exclude it, or read
  the hit before treating red as real.
- STACKED UNBANKED edits can corrupt a file past backup recovery - git-revert to the last
  COMMIT and rebuild in ONE clean patch; commit-per-patch bounds the blast radius.
- A claim is a CLAIM until seen on disk - which is why every session opens with the reconcile.

---

## 15. ADDENDUM - OUTPUT DISCIPLINE

After every patch, show a compacted list of what changed (UI/behavior), so the human can
check the outcome. Logic-only -> one or two sentences.

---

## 16. PROJECT FACTS (pure reference - fill in, then look UP; never read linearly)

[ADAPT: everything project-local goes here - the stuff you look up, never read top-to-bottom.
Suggested slots:]
- **Layout:** package roots + import paths; where patches/docs live vs source.
- **Run/test:** how to launch; the test command; any plugin that must be installed.
- **Commit/backup seam:** the exact command(s); any separate backup repo for gitignored files.
- **Reconcile:** the session-start script and what it asserts.
- **Tools installed:** profilers, linters, CLIs, with their invocation.
- **Live seam:** the REPL/socket/devtools bridge and how to reach it (s2.1).
- **Environment gotchas:** anything about this machine that surprised you once (a shell that
  doesn't source rc, a port collision, a restart that's always cold).

- A guessed-module import inside try/except-pass is invisible to every downstream smoke - grep the callee's `def` line in the target module INSIDE delivery, pre-ship.
- A rename/refactor sweep's scope includes the TEST tree (fixture env setters, stub signatures, assert literals); an inert guard is worse than none. Worklists without DONE stamps resurrect - stamp at land-time.
- A data scrub scoped by OBSERVED INSTANCES misses generations - fixture pollution
  recurs per test run; census-first by PATTERN over the whole table (the rename
  spellings rule, scrub edition), then eligibility-check per hit (1119/1123/1124:
  three generations survived an instance-list scrub).
- A user-facing verb shipped without a harness scenario is the lurk-space - the
  snapshot restore path detached HEAD + doubled bars, caught only by live use
  (1120/1125). New user-facing verb -> an H5 scenario in the same phase, exercising
  verb->continue->verb.
- SIDE-QUESTIONS NEVER STOP THE MAIN LINE (HARD): answer briefly AND continue the frontier work in the same reply.
- Never mix git homes in one add line - commit blocks name main-repo files only; secondary-repo content rides its own add.
- Grep a cross-module callee's def line INCLUDING ITS RETURN SHAPE before delivery - a prose "signature guessed" warning gates nothing.
