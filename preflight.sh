#!/usr/bin/env bash
# preflight_core.sh - TEMPLATE. The 3-phase session reconcile skeleton:
#   1) GIT   2) CLEAN .bak   3) VERIFY (layout + project asserts)
# Grep "[ADAPT" for every slot. Project asserts plug into PHASE 3 - the
# language layers (python.md s4 etc.) describe the assert recipes.
# FILLED from preflight_core.sh b093797d7bf9 - GENERATED, do not hand-edit;
# project asserts live in werk/preflight_local.sh (sourced in PHASE 3);
# regenerate: python3 /home/dave/Progs/werkguide/werkguide.py project preflight .
# The seat folder, read from the local ini which wins per key. Empty seat
# resolves to the working folder itself, which is the pre-87 layout (w96-g103).
_SEAT=$(sed -n "s/^seat *= *//p" werkguide.local.ini werkguide.ini 2>/dev/null | grep -v "^$" | head -1)
# dvs-2605: the kind-then-seat layout first (r-2071), then the flat one, then werk itself
if [ -n "$_SEAT" ] && [ -d "werk/seats/$_SEAT" ]; then _SD="werk/seats/$_SEAT"; elif [ -n "$_SEAT" ] && [ -d "werk/$_SEAT" ]; then _SD="werk/$_SEAT"; else _SD="werk"; fi

set -u
# w106-g132: git is a BRANCH rather than a precondition. Ten phase-3 checks
# need no git and every one was refused by a phase they do not depend on,
# measured at a multi-fork testbench whose root is not a repository. A
# skipped phase prints its reason and the summary counts it (wg-0446).
NOGIT=0
ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"
if [ -z "$ROOT" ]; then NOGIT=1; ROOT="$(pwd)"; fi
cd "$ROOT" || exit 1

# [ADAPT: env activation - venv/conda; report-only or auto-activate]
# [ADAPT: SRC=<source root>  BAKDIR=docs/.bak]
SRC="."
BAKDIR="werk/.bak"

ARG_MSG="${1:-}"
pause() {
  local a=""
  if { : > /dev/tty; } 2>/dev/null; then
    sleep 0.3  # dvs-4334: the brief filter drains before the prompt paints
    printf "%s [Y/n] " "$1" > /dev/tty
    read -r a < /dev/tty || a="y"
    [ -n "$a" ] || a="y"  # dvs-4334: a bare Enter accepts
    echo "$1 -> ${a:-none}"  # dvs-4438: the tty prompt carried the default
  else
    echo "$1 [y/N] - no controlling terminal, assumed N (w110-g7)"
    return 1
  fi
  [ "$a" = "y" ] || [ "$a" = "Y" ]
}

# Full-run log, overwritten each run (paste-once)
mkdir -p werk/logs; LOG="werk/logs/preflight.log"  # dvs-2604: the reconcile log under werk/logs
# dvs-4327: the terminal takes the brief, the log takes every line (w194-d1).
# dvs-4328: KEEP WINS, then drop, then dedup. A line matching NEITHER set
# SURVIVES, so an unanticipated line is never lost (w194-d4), and fflush
# runs per line because awk block-buffers on a pipe just as grep does.
PF_KEEP='^####|^  (when|fetch|repo|merge|prompt|walk) |!!|[?][?]|!>|ATTENTION|ABORT|REFUSED|VERDICT|FAIL|^  checks |^>> |^[[]|files changed|ALL GREEN|NEXT:'  # dvs-4329
PF_DROP='^ *(OK|[.][.]) |^   TUTORIAL|^   .hint site|REPORT: |^$|^## |^ ?[MADRU] |[|] +[0-9]+ |deep: '  # dvs-4334
if [ "${1:-}" = "--full" ]; then
  exec > >(tee "$LOG" | awk '/^=== / { h = $0; next } { if (h != "") { print h; h = "" } print; fflush() }') 2>&1
else
  exec > >(tee "$LOG" | awk -v k="$PF_KEEP" -v d="$PF_DROP" '($0 ~ k || $0 !~ d) && !s[$0]++ { if ($0 ~ /^=== /) { h = $0; next } if (h != "") { print h; h = "" } print; fflush() }') 2>&1
fi

echo "############ RUN ############"
printf "  when   %s\n" "$(date '+%F %T')"
# w106-g140: the RUN header reads git before either phase is gated, so two
# fatal lines survived a run reporting both git phases skipped. Under NOGIT
# the header states what it cannot read rather than letting git fail into it.
if [ "$NOGIT" = "1" ]; then
  _br="-"; _up=""; _ah="0"; _bh="0"
  printf "  repo   %s   NOT A GIT REPOSITORY - no branch, no remote, no counts\n" "$ROOT"
else
_br=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "?")
# werkguide-056: a working copy reports nothing about a remote until somebody fetches, so
# every ahead/behind count before this line was measured on stale refs (w90-g31). The fetch
# never gates - it prints what it found and the reconcile continues offline.
if git remote | grep -q .; then
  if timeout 20 git fetch --quiet --all 2>/dev/null; then
    printf "  fetch  OK   %s\n" "$(git remote | tr '\n' ' ')"
  else
    printf "  fetch  FAILED or timed out - counts below are against STALE refs\n"
  fi
else
  printf "  fetch  no remote configured\n"
fi
_up=$(git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null || true)
_ah=""
if [ -n "$_up" ]; then
  _ah=$(git rev-list --count "$_up..HEAD" 2>/dev/null || echo "?")
  _bh=$(git rev-list --count "HEAD..$_up" 2>/dev/null || echo "?")
  printf "  repo   %s   %s, %s ahead / %s behind %s (fetched above)\n" "$ROOT" "$_br" "$_ah" "$_bh" "$_up"
else
  printf "  repo   %s   %s, NO upstream - nothing proven pushed\n" "$ROOT" "$_br"
fi
fi
# dvs-3022: the agreement moved to the seat folder at dvs-2978. _readfirst resolves
# it per seat in python; this is the same resolution for the shell rungs, with the
# pre-move path as the fallback so a project with no seat still reads.
_RF="werk/READ_FIRST.md"
for _c in werk/seats/*/READ_FIRST.md; do [ -f "$_c" ] && _RF="$_c"; done
for _c in werk/seats/*/layers.md; do [ -f "$_c" ] && _RF="$_c"; done
for _c in werk/collabs/*/layers.md; do [ -f "$_c" ] && _RF="$_c"; done
for _c in werk/walks/*/walk-*/agreement.md; do [ -f "$_c" ] && _RF="$_c"; done
# r-3107: the agreement is WORKING_AGREEMENT.md now; the old names above still read a folder merged before
for _c in werk/WORKING_AGREEMENT.md werk/seats/*/WORKING_AGREEMENT.md werk/collabs/*/WORKING_AGREEMENT.md werk/walks/*/walk-*/WORKING_AGREEMENT.md; do [ -f "$_c" ] && _RF="$_c"; done
_rf="$_RF"
if [ -f "$_rf" ]; then
  _ms=$(grep -om1 'MERGED by werkguide [0-9a-f]*' "$_rf" | awk '{print $NF}')
  printf "  merge  %s   (%s, %s lines)\n" "${_ms:-NO STAMP}" "$_rf" "$(wc -l < "$_rf")"
else
  printf "  merge  no %s on disk\n" "$_rf"
fi
# w90-g48: the tool writes SYSTEM_PROMPT_<name>.md and this globbed the lowercase form,
# so the stamp read none and wg-0453 lost its only signal that the installed copy matches.
_spf=$(ls $_SD/SYSTEM_PROMPT_*.md 2>/dev/null | head -1 || true)
if [ -n "$_spf" ]; then
  _ss=$(grep -om1 'sysprompt [0-9a-f]*' "$_spf" | awk '{print $NF}')
  printf "  prompt %s   (%s on disk; the INSTALLED copy is a claim only the model can state)\n" "${_ss:-NO STAMP}" "$_spf"
  # r-451: the stamp alone says nothing about whether it predates the corpus
  # it was generated from. Layer edits land mid-walk and the prompt regenerates
  # at close, so staleness here is the ordinary state and this reports rather
  # than reds - a red on the ordinary state stops being read (wg-0446).
  _lc=$(git log -1 --format=%h -- src/werkguide/layers/ 2>/dev/null || true)
  _pc=$(git log -1 --format=%h -- "$_spf" 2>/dev/null || true)
  if [ -n "$_lc" ] && [ -n "$_pc" ] && [ "$_lc" != "$_pc" ]; then
    _nb=$(git rev-list --count "$_pc".."$_lc" -- src/werkguide/layers/ 2>/dev/null || echo "?")
    if [ "$_nb" != "0" ]; then
      printf "  ..   prompt generated at %s, layers moved %s commit(s) since (%s) - regenerate at close\n" "$_pc" "$_nb" "$_lc"
    fi
  fi
else
  printf "  prompt none generated for this project\n"
fi
_ow=""
[ -f $_SD/.session/OPEN.ini ] && _ow=$(grep -m1 '^walk' $_SD/.session/OPEN.ini | tr -d ' ' | cut -d= -f2)
for _wd in werk/walks/*/walk-*/; do [ -f "$_wd/session.json" ] && ! ls "$_wd"reports/*-final.md > /dev/null 2>&1 && _ow=$(basename "$_wd" | sed "s/^walk-\([0-9]*\).*/\1/"); done
_lw=$(ls $_SD/.session/walk-*.ini 2>/dev/null | grep -o '[0-9]\{1,\}' | sort -n | tail -1 || true)
if [ -n "$_ow" ]; then
  printf "  walk   %s OPEN\n" "$_ow"
elif [ -n "$_lw" ]; then
  printf "  walk   none open, last closed %s - a per-walk store refuses until session open\n" "$_lw"
else
  printf "  walk   none open, no archived walk state found\n"
fi
echo
echo "############ PHASE 1 - GIT ############"
if [ "$NOGIT" = "1" ]; then
  echo "  SKIPPED - $ROOT is not a git repository. Nothing here is proven:"
  echo "            not the tree state, not unpushed work, not the branch."
  echo "            Only werk/ and any nested clone carry git (w106-b135)."
else
git status -sb; echo
DIRTY=$(git project status --porcelain | wc -l)
if [ "$DIRTY" -eq 0 ]; then
  echo ">> Tree CLEAN. Skipping to cleanup."
else
  git diff --stat HEAD; echo
  echo ">> $DIRTY uncommitted."
  if pause ">> Stage ALL + commit?"; then
    git add -A; git status -s; echo
    MSG="$ARG_MSG"
    if [ -z "$MSG" ] && { : > /dev/tty; } 2>/dev/null; then
      printf ">> Commit message: " > /dev/tty
      read -r MSG < /dev/tty || MSG=""
    fi
    case "$MSG" in *[![:space:]]*) ;; *) MSG="reconcile: $(git diff --cached --name-only | wc -l) file(s) - $(git diff --cached --name-only | head -5 | xargs -r -n1 basename | paste -sd, -)";; esac
    git commit -m "$MSG" || { echo "!! commit failed - STOPPING"; exit 1; }
  else
    echo "!! Declined. Cleanup UNSAFE with uncommitted work. STOPPING."; exit 0
  fi
fi
DIRTY2=$(git project status --porcelain | grep -v '^??' | wc -l)
[ "$DIRTY2" -ne 0 ] && { echo "!! tracked files still modified - STOPPING"; exit 1; }
if [ -z "$_up" ]; then
  echo "  !> no upstream configured - nothing proven pushed"
elif [ "$_ah" = "0" ]; then
  _ah=$(git rev-list --count "$_up..HEAD" 2>/dev/null || echo 0)  # dvs-2669: recount after the commit stage
  [ "$_ah" = "0" ] && echo "  OK  0 unpushed against $_up" || echo "  !> $_ah commit(s) unpushed against $_up - local only until pushed (counted after the commit)"
else
  echo "  !> $_ah commit(s) unpushed against $_up - local only until pushed"
fi
echo ">> Clean. Proceeding."; echo
fi

echo "############ PHASE 2 - CLEANUP (.bak + strays) ############"
if [ "$NOGIT" = "1" ]; then
  echo "  SKIPPED - the stray sweep reads git ls-files, so it needs a"
  echo "            repository. Backups under $BAKDIR are UNSWEPT here."
else
mapfile -t STRAYS < <(git ls-files --others --exclude-standard | while read -r f; do [ -f "$f" ] && [ ! -s "$f" ] && echo "$f"; done)
if [ "${#STRAYS[@]}" -gt 0 ]; then
  echo "  !!  zero-byte untracked strays (echo-hazard class):"
  printf '   %s\n' "${STRAYS[@]}"
fi

echo "=== STALE-ORDER (the walk order merge field vs live merge) ==="
# [ADAPT: skip if this project has no checkout tooling]
# The remedy names the resolved generator path rather than a bracket placeholder, because
# a reader pastes what the line prints and a placeholder is not a command.
# Severity follows walk state: a re-merge inside an open walk stales the payload by
# construction and close regenerates it, so the mismatch is debt while a walk is open and
# a failure once none is. A red on a legitimate state is a red that gets waved through.
# A missing stamp line stays a failure either way, because a hand-written imitation is not
# a state any close repairs.
WGPATH="/home/dave/Progs/werkguide"
# _stamp_width (dvs-3723, r-2332): the whole stamp, like the rungs at 87, 96 and 275.
# A fixed seven compared 7dc07c3 against the eight-character 7dc07c3b and red on a
# payload emitted seconds earlier; sha() returns %h, whose width is a git setting.
MS=$(grep -om1 "MERGED by werkguide [0-9a-f]*" "$_RF" 2>/dev/null | awk '{print $NF}')
_ORD=$(ls -t werk/runs/walks/*/runs/walk-*/ORDER.md 2>/dev/null | head -1)
TS=$(grep -m1 "^composed: " "$_ORD" 2>/dev/null | sed "s/.*merge //; s/ .*//")
if [ -n "$_ow" ]; then _tsev='  !> '; _twhy=" - walk $_ow is open, so close regenerates it"
else _tsev='  !!  '; _twhy=''; fi
if [ -z "$_ORD" ]; then
  if grep -q "CHECKOUT RITUAL" "$_RF" 2>/dev/null; then
    echo "${_tsev}checkout tooling described in the agreement but no walk order exists$_twhy"
    echo "      NEVER hand-write an order - it is generated: python3 $WGPATH/werkguide.py transfer ."
  else
    echo "  ..  no walk order (checkout tooling not wired)"
  fi
elif [ -z "$TS" ]; then
  echo "  !!  the walk order has NO composed head - suspected hand-written imitation; regenerate: python3 $WGPATH/werkguide.py transfer ."
elif [ "$TS" = "$MS" ]; then
  echo "  OK  the walk order merge $TS matches"
else
  echo "${_tsev}the walk order is STALE (merge $TS vs $MS)$_twhy - regenerate: python3 $WGPATH/werkguide.py transfer ."
fi
# Two roots take different rules. Under SRC only the .bak pattern marks a stray, while
# BAKDIR is enumerated whole because its writers use several suffixes - .freeze,
# .walkNN, .stage and a bare patch number all appeared there. A pattern-only sweep left
# 52 of 56 files in place at walk 59 while its own prompt said ALL.
# The two counts come from the two finds rather than from grepping the paths, because
# BAKDIR is itself named .bak, so every path under it matches the pattern the count is
# meant to distinguish - it would have read 52 of 52 against a true basename count of 0.
_bdn=$(printf '%s' "$BAKDIR" | sed 's#^\./##; s#/*$##')
_bdr=$(printf '%s' "$_bdn" | sed 's#\.#\\.#g')
mapfile -t BAKS_D < <(find "$BAKDIR" -type f 2>/dev/null | sed 's#^\./##' | sort -u)
mapfile -t BAKS_S < <(find "$SRC" -type f -name '*.bak*' 2>/dev/null | sed 's#^\./##' | grep -v "^$_bdr/" | sort -u)
mapfile -t BAKS < <(printf '%s\n' ${BAKS_D[@]+"${BAKS_D[@]}"} ${BAKS_S[@]+"${BAKS_S[@]}"} | sed '/^$/d' | sort -u)
if [ "${#BAKS[@]}" -eq 0 ]; then
  echo ">> No backup files under $SRC or $_bdn."
else
  echo "   ${#BAKS[@]} backup file(s): ${#BAKS_D[@]} in $_bdn (all kinds), ${#BAKS_S[@]} stray *.bak* elsewhere under $SRC"
  _bo=$(ls -lt --time-style="+%F %H:%M" "${BAKS[@]}" 2>/dev/null | tail -1 | awk '{print $6, $7}')
  echo "   oldest $_bo"
  if [ "${#BAKS[@]}" -le 10 ]; then
    ls -lt --time-style="+%F %H:%M" "${BAKS[@]}" 2>/dev/null | awk '{print "   " $6, $7, $8}'
  else
    echo "   full list: find $_bdn -type f"
  fi
  if pause ">> Delete ALL ${#BAKS[@]}?"; then
    rm -f -- "${BAKS[@]}"; echo ">> deleted ${#BAKS[@]}."
  else
    echo ">> kept ${#BAKS[@]}."
  fi
fi
echo
fi
echo "############ PHASE 3 - VERIFY ############"

echo "=== KEY FILES (exists? lines) ==="
# [ADAPT: list every file whose absence means a broken tree]
for f in "$_RF"; do
  if [ -f "$f" ]; then printf "  OK  %5s  %s\n" "$(wc -l < "$f")" "$f"
  else printf "  ??  %5s  %s\n" "-" "$f"; fi
done
echo

echo "=== PROJECT ASSERTS ==="
[ -f werk/preflight_local.sh ] && . werk/preflight_local.sh
# [ADAPT: plug the layer assert recipes in here, escalation order:
#   python.md s4: py_compile -> import -> cycle-walk -> INVOKE keystones
#                 -> stubbed run on a TMP store copy
#   svelte.md s5: npm run build tail (post-apply validator)
#   react.md  s5: bundler/tsc pass + endpoint contract asserts
#  Every assert prints "  OK  <what>" or "  !!  <what>" - the summary greps these.]
echo "=== CHECKS reconcile - the rows [checks] reconcile declares in werkguide.ini ==="
python3 "$WGPATH/werkguide.py" project checks . --moment reconcile 2>&1
echo
echo "=== WERKGUIDE MERGE STAMP ==="
# [ADAPT: WERKGUIDE=<path to the werkguide clone>; delete this block if the
#  project does not use a merged agreement]
WERKGUIDE="/home/dave/Progs/werkguide"
RF="$_RF"
if [ -f "$RF" ] && [ -d "$WERKGUIDE/.git" ]; then
  STAMP=$(grep -om1 "MERGED by werkguide [0-9a-f]*" "$RF" | awk '{print $NF}')
  # The merge basis is the last commit touching an input the merge READS, meaning src/werkguide/layers/
  # or the generator, rather than repository HEAD. Measured at walk 34: 20 of 40 commits
  # touched neither, so this rung redded a stamp that was in fact current on roughly half
  # of all commits, and a rung that reds on a clean tree is a rung whose red gets waved
  # through. One question, one algorithm (queue-402, wg-0027).
  CUR=$(git -C "$WERKGUIDE" log -1 --format=%h -- src/werkguide/layers/ 'werkguide*.py')
  [ -n "$CUR" ] || CUR=$(git -C "$WERKGUIDE" rev-parse --short HEAD)
  if [ -z "$STAMP" ]; then echo "  ??  $RF carries no merge stamp"
  elif [ "$STAMP" = "$CUR" ]; then
    SLINES=$(grep -om1 "lines: [0-9]*" "$RF" | grep -o "[0-9]*")
    FLINES=$(wc -l < "$RF")
    if [ -n "$SLINES" ] && [ "$FLINES" -lt "$SLINES" ]; then
      echo "  !!  TRUNCATED: file $FLINES lines, stamp claims $SLINES - re-merge and investigate"
    else echo "  OK  merge current ($CUR, $FLINES lines)"
    fi
  else echo "  !!  stale merge: built from $STAMP, werkguide at $CUR - run: python $WERKGUIDE/werkguide.py agreement build <project>"
  fi
else
  echo "  ??  no merged agreement beside preflight or werkguide path unset [ADAPT]"
fi
echo


echo "############ SUMMARY ############"
sleep 0.3
NPASS=$(grep -c "^  OK " "$LOG" || true)
NFAIL=$(grep -c "^  !! " "$LOG" || true)
NMISS=$(grep -c "^  ?? " "$LOG" || true)
# The attention class carries two prefixes while cmd_status still emits its own.
# Counting both is the bridge: a verdict blind to a warning it printed is worse
# than one vocabulary too many, and the second pattern retires with the tool patch.
NATT=$(grep -cE '^  !> |ATTENTION:' "$LOG" || true)
if [ "$NOGIT" = "1" ]; then
  echo "  checks $NPASS pass   $NFAIL fail   $NMISS missing   $NATT attention   1 phase SKIPPED"
  echo "  !>  PHASE 1 and PHASE 2 were SKIPPED - $ROOT is not a"
  echo "      git repository, so nothing here proves anything about git state,"
  echo "      unpushed work or backups (w106-g132). Phase 3 ran whole."
else
  echo "  checks $NPASS pass   $NFAIL fail   $NMISS missing   $NATT attention"
fi
if [ "$NFAIL" -ne 0 ] || [ "$NMISS" -ne 0 ]; then
  echo "  VERDICT: RED - $NFAIL failing, $NMISS missing; the frontier waits"
  grep -E '^  (!!|\?\?) |^  !> |ATTENTION:' "$LOG"
elif [ "$NATT" -ne 0 ]; then
  echo "  VERDICT: GREEN WITH DEBT - nothing blocks the frontier, $NATT item(s) owe attention"
  grep -E '^  !> |ATTENTION:' "$LOG"
else
  echo "  VERDICT: GREEN - nothing blocks the frontier and nothing owes attention"
fi
  echo "  NEXT: open on the payload - the OPENING in werk/<seat>/transfer.txt is the frontier reading (w154-d20)"
echo ">> full log: $LOG (overwritten each run)"
