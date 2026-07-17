#!/usr/bin/env bash

RF="werk/READ_FIRST.md"
WSTAMP=$(grep -om1 "MERGED by werkguide [0-9a-f]*" "$RF" | awk '{print $NF}')
WHEAD=$(git -C "$HOME/Progs/werkguide" rev-parse --short HEAD 2>/dev/null)
if [ -z "$WSTAMP" ]; then echo "  !!  READ_FIRST.md carries no merge stamp"
elif [ -z "$WHEAD" ]; then echo "  ..  layer repo unreachable, stamp $WSTAMP unverified"
elif [ "$WSTAMP" != "$WHEAD" ]; then echo "  !!  merge STALE ($WSTAMP vs layers $WHEAD) - re-merge"
else echo "  OK  merge current ($WSTAMP)"; fi


# --- VENV-AUTO: self-activate for this script's python calls ---
if [[ -z "$VIRTUAL_ENV" ]]; then
    if [ -f "venv/bin/activate" ]; then
        source venv/bin/activate
        echo ">> venv activated (script scope)"
    else
        echo "!! venv/ not found - python calls may use system interpreter"
    fi
fi
# preflight.sh (V10) — checkout hygiene, three gated phases:
#   1) GIT  2) CLEAN .bak  3) VERIFY (paths + ROADMAP_V12 §11 reconcile)
# §11 imports the moved store_* families (322-329) so shims are tested, not
# file-local greps; then INVOKE-asserts the keystones (337: import-resolves !=
# call-resolves, the 335 class). Frontier = Phase K (memory lifecycle).
set -u
ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT" || { echo "not a git repo"; exit 1; }
SRC="src/craftwerk"
ROOTDIR="$(git rev-parse --show-toplevel)"
if [ -z "${VIRTUAL_ENV:-}" ] && [ -f "venv/bin/activate" ]; then
  echo ">> venv not active — activating venv/"; source venv/bin/activate
fi
PY="${VIRTUAL_ENV:-x}/bin/python"; [ -x "$PY" ] || PY=python3

ARG_MSG="${1:-}"
pause() { read -rp "$1 [y/N] " a; [ "$a" = "y" ] || [ "$a" = "Y" ]; }

# --- FULL-RUN LOG (all phases) -> werk/, overwrites each run (paste-once) ---
S11LOG="werk/preflight.log"
exec > >(tee "$S11LOG") 2>&1

echo "############ PHASE 1 — GIT ############"
git status -sb; echo
DIRTY=$(git status --porcelain | wc -l)
if [ "$DIRTY" -eq 0 ]; then
  echo ">> Tree CLEAN. Skipping to cleanup."
else
  git diff --stat HEAD; echo
  echo ">> $DIRTY uncommitted (D old / ?? new = RENAME, safe)."
  if pause ">> Stage ALL + commit?"; then
    git add -A; git status -s; echo
    MSG="$ARG_MSG"; [ -z "$MSG" ] && read -rp ">> Commit message: " MSG
    [ -z "$MSG" ] && MSG="session checkout: stage working tree"
    git commit -m "$MSG" || { echo "!! commit failed — STOPPING"; exit 1; }
  else echo "!! Declined. Cleanup UNSAFE with uncommitted work. STOPPING."; exit 0; fi
fi
echo
DIRTY2=$(git status --porcelain | grep -v '^??' | wc -l)
[ "$DIRTY2" -ne 0 ] && { echo "!! tracked files still modified — STOPPING"; git status -sb; exit 1; }
echo ">> Clean. Proceeding."; echo

echo "############ PHASE 2 — CLEANUP (.bak) ############"
# .bak now live under werk/.bak/ (gitignored) AND any stragglers under src/.
mapfile -t BAKS < <(find "$SRC" werk/.bak -type f -name '*.bak*' 2>/dev/null)
if [ "${#BAKS[@]}" -eq 0 ]; then echo ">> No .bak files."
else
  printf '   %s\n' "${BAKS[@]}"
  if pause ">> Delete ALL ${#BAKS[@]} .bak?"; then find "$SRC" werk/.bak -type f -name '*.bak*' -delete; echo ">> deleted."
  else echo ">> kept."; fi
fi
echo

echo "############ PHASE 3 — VERIFY (paths + §11 reconcile) ############"

echo "=== GIT ==="
# patch593: fossil-incident guard - HEAD must stay on the main family (589 class)
_hb=$(git rev-parse --abbrev-ref HEAD)
if [ "$_hb" = "main" ] || [ "$_hb" = "master" ]; then echo "  OK  HEAD on $_hb (no shadow checkout)"; else echo "  !!  HEAD on '$_hb' - shadow/fossil checkout?"; fi; git log --oneline -3; git status -sb; echo

echo "=== pytest-qt (else test_agent_review is a SILENTLY INERT guard) ==="
PYTHONPATH=src "$PY" -c "import pytestqt; print('  OK  pytest-qt installed')" \
  2>/dev/null || echo "  !!  pytest-qt MISSING — test_agent_review will ERROR at setup, not fail"
echo

echo "=== BATON (expect exactly ONE werk/FOLLOWUP_*.md) ==="
mapfile -t FUS < <(ls werk/FOLLOWUP_*.md 2>/dev/null)
if [ "${#FUS[@]}" -eq 1 ]; then printf "  OK  baton: %s\n" "${FUS[0]}"
elif [ "${#FUS[@]}" -eq 0 ]; then echo "  !!  NO baton in werk/ - checkout broken"
else printf "  !!  %s batons in werk/ - archive the older to werk/legacy/followups/\n" "${#FUS[@]}"; fi
[ -d werk/legacy/followups ] && echo "  OK  werk/legacy/followups/" || echo "  !!  werk/legacy/followups/ MISSING"
[ -d werk/legacy/roadmaps ]  && echo "  OK  werk/legacy/roadmaps/"  || echo "  !!  werk/legacy/roadmaps/ MISSING"
echo

echo "=== KEY FILES (exists? lines) ==="
for f in \
  werk/ROADMAP_V12.md werk/READ_FIRST.md werk/USER_TODO.md \
  werk/concepts/append-only-spine.md werk/concepts/context-management.md \
  werk/concepts/skill-system.md werk/concepts/engineering-lessons.md \
  werk/concepts/README.md patches/README_patches.md \
  "$ROOTDIR/agentkern/store_db.py" "$ROOTDIR/agentkern/session_store.py" "$ROOTDIR/agentkern/store_cleanup.py" \
  "$ROOTDIR/agentkern/store_compaction.py" "$ROOTDIR/agentkern/store_skills.py" "$ROOTDIR/agentkern/store_files.py" \
  "$ROOTDIR/agentkern/git_tools.py" "$ROOTDIR/agentkern/tool_registry.py" "$ROOTDIR/agentkern/ai_client.py" \
  "$ROOTDIR/agentkern/skills.py" "$ROOTDIR/agentkern/debug.py" "$ROOTDIR/agentkern/compaction.py" \
  "$SRC/ui_qt/agent_controller.py" "$SRC/ui_qt/shared/threads.py" "$SRC/ui_qt/bridge.py" \
  "$SRC/ui_qt/chat_replay_manager.py" "$ROOTDIR/agentkern/file_tree_state.py" \
  "$SRC/ui_qt/main_window.py" "$SRC/ui_qt/components/token_inspector.py" \
  "$SRC/ui_qt/assets/chat_render.js" ; do
  if [ -f "$f" ]; then printf "  OK  %5s  %s\n" "$(wc -l < "$f")" "$f"
  else                 printf "  ??  %5s  %s\n" "-" "$f"; fi
done
echo

echo "=== §11 RECONCILE (import-asserts — tests shims, not file-local greps) ==="
PYTHONPATH=src "$PY" - <<'PY'
import importlib
ok = lambda m: print(f"  OK  {m}")
bad = lambda m: print(f"  !!  {m}")
def has(modname, *names):
    try: mod = importlib.import_module(modname)
    except Exception as e:
        for n in names: bad(f"{modname}.{n}  (import FAILED: {e})")
        return
    for n in names:
        (ok if hasattr(mod, n) else bad)(f"{modname}.{n}")
# spine base (329) + shims: store_* names resolve THROUGH session_store
has("agentkern.store_db","connect","append_event","next_seq","_migrate")
has("agentkern.session_store",
    "connect","append_event","next_seq",
    "drop_turns","delete_turns","_delete_eligible","collect_dropped","context_manifest",
    "set_turn_status_range","tool_result_ids_in_span",
    "save_finding","loaded_files_in_context","rollup_summaries","load_active_context")
has("agentkern.store_cleanup","drop_turns","delete_turns","context_manifest")
has("agentkern.store_compaction","load_active_context","rollup_summaries")
has("agentkern.store_skills","tool_result_ids_in_span")
has("agentkern.store_files","save_finding","loaded_files_in_context")
has("agentkern.git_tools","commit_edit","ensure_repo")
has("craftwerk.ui_qt.shared.threads",
    "_StoreScanThread","_IdleCompactionThread","_L2RollupThread","_TokenCountThread")
has("craftwerk.ui_qt.chat_replay_manager","chat_history_to_js")
has("agentkern.file_tree_state","dir_state","selected_files")
# 329: store_db must NOT import session_store (the cycle stays dead)
import ast, pathlib
sdb = pathlib.Path("agentkern/store_db.py").read_text()
cyc = [n for n in ast.walk(ast.parse(sdb))
       if isinstance(n, ast.ImportFrom) and n.module and "session_store" in n.module]
(bad if cyc else ok)("store_db imports NO session_store (cycle dead, 329)")
# 327: controller shim for moved threads
import craftwerk.ui_qt.agent_controller as ac, craftwerk.ui_qt.shared.threads as th
for n in ("_IdleCompactionThread","_L2RollupThread","_TokenCountThread"):
    (ok if getattr(ac,n,None) is getattr(th,n) else bad)(f"agent_controller shim -> threads.{n}")
# 328: dead methods gone
src = open("src/craftwerk/ui_qt/agent_controller.py").read()
for n in ("_dedup_skill_bodies_in_store","_dedup_reread_in_store"):
    (bad if n in src else ok)(f"328 swept: {n} ABSENT")
# A5 (332/333): delete IS a gated agent tool now (NOT L3-UI-only anymore)
has("agentkern.tool_registry",
    "DropTurnsTool","CollectDroppedTool","DeleteTurnsTool","ContextManifestTool")
# no literal WRITE_TOOLS constant (skill-system §4.2 caveat)
import subprocess
r = subprocess.run(["grep","-c","WRITE_TOOLS = {","agentkern/tool_registry.py"],capture_output=True,text=True)
(ok if r.stdout.strip()=="1" else bad)("WRITE_TOOLS set on ToolRegistry (one gate; 424 flipped stale assert)")
r = subprocess.run(["grep","-c","READ_TOOLS = {","agentkern/tool_registry.py"],capture_output=True,text=True)
(ok if r.stdout.strip()=="1" else bad)("READ_TOOLS set (G2 deny-list wired, 423)")
# 451/456 positive asserts (458b: in-process - this block has no run() helper)
import agentkern.tool_registry as _tr458
(ok if ("propose_skill" in open("agentkern/tool_registry.py").read()) else bad)("ProposeSkillTool registered (451)")
has("agentkern.skills", "install_pending_skill")
from agentkern.sandbox_policy import is_policy_bearing as _ipb458
from pathlib import Path as _P458
(ok if not _ipb458(_P458(".craftwerk/pending_skills/x/SKILL.md"), _P458(".")) else bad)("pending_skills carve-out in is_policy_bearing (451)")
has("craftwerk.ui_qt.components.skill_store", "SkillStorePanel")
has("agentkern.store_db", "list_pending_tasks")
PY
echo

echo "=== SCHEMA user_version (expect 34, 1072) ==="
# 1012: grep|head exits 0 even on no match -> count explicitly, fail LOUD
_sv=$(grep -cE "_set_user_version\(conn, 34\)" "$ROOTDIR/agentkern/store_db.py" 2>/dev/null)
if [ "$_sv" -ge 1 ]; then echo "  OK  schema bump to 34 present (store_db.py)"
else echo "  !!  schema-34 bump NOT FOUND in store_db.py - migration regressed or version moved"; fi
echo

echo "=== NEGATIVE checks (still-unbuilt — expect NOT present) ==="
grep -q "tokens_folded" "$ROOTDIR/agentkern/store_compaction.py" 2>/dev/null \
  && echo "  OK  tokens_folded PRESENT (948 - compaction header)" || echo "  !!  tokens_folded MISSING from store_compaction.py (948 REGRESSION)"
# B1 frontier: snapshots TABLE present, snapshot CODE absent (clean build)
grep -q "CREATE TABLE IF NOT EXISTS snapshots" "$ROOTDIR/agentkern/store_db.py" 2>/dev/null \
  && echo "  OK  snapshots table present (B1 substrate)" || echo "  !!  snapshots table MISSING from store_db"
if grep -rqE "def create_snapshot|def restore_snapshot" "$ROOTDIR/agentkern/" 2>/dev/null; then
  echo "  OK  snapshot create/restore code present (B1 COMPLETE 339-355)"
else
  echo "  !!  snapshot code MISSING — B1 REGRESSION"
fi
echo

echo "=== KEPT PROBES (leak-probe 236) ==="
grep -rn "leak-probe" "$SRC/ui_qt/assets/chat_render.js" 2>/dev/null | head -1
echo

echo "=== INVOKE-CHECK (337: call keystones, assert the VALUE — import != call) ==="
PYTHONPATH=src "$PY" -c "
from agentkern.session_store import context_manifest, loaded_files_in_context
m = context_manifest('qt_session')
a = [i for i in m if i.get('kind')=='turn' and i.get('in_assembler')]
tok = sum(int(i.get('tokens') or 0) for i in a)
assert tok > 0, 'FAIL: context_manifest in_assembler tokens=0 (the 335 class — helper unbound, bare-except eaten)'
print(f'  OK  context_manifest: {len(a)} in_assembler, {tok} tok')
f = loaded_files_in_context('qt_session')
assert f is not None, 'FAIL: loaded_files_in_context None (the 336 class — _current_seq_value unbound)'
print(f'  OK  loaded_files_in_context: {len(f)} rows')
" || echo '  !!  INVOKE-CHECK FAILED — an extracted fn resolves as a name but raises on call (the 335/336 class)'
echo

echo "=== DELTA-0 RECONCILE (manifest total == assembler total; context-mgmt s4.3) ==="
PYTHONPATH=src "$PY" -c "
from agentkern.session_store import load_active_context, context_manifest
from agentkern.compaction import estimate_tokens
direct = sum(estimate_tokens(m) for m in load_active_context('qt_session'))
from agentkern.store_compaction import assemble_with_attribution
_, attr = assemble_with_attribution('qt_session')
amap = {k: v['tokens'] for k, v in attr['items'].items()}
mism = []
man = 0
for i in context_manifest('qt_session'):
    if not i.get('in_assembler'): continue
    man += int(i.get('tokens') or 0)
    eid = i.get('event_id')
    if eid not in amap or int(i.get('tokens') or 0) != amap[eid]:
        mism.append((eid, i.get('tokens'), amap.get(eid)))
d = man - direct
tag = '  OK ' if d == 0 and not mism else '  !! '
print(f'{tag} delta-0: assembler={direct} manifest={man} delta={d} per-item-mismatches={len(mism)}')
for x in mism[:5]: print('      mismatch:', x)
" || echo '  !!  delta-0 probe crashed'
echo
echo "=== SPLIT-PAIR DETECTOR (P3/1021: 528 scrubber drops == 0 forever) ==="
PYTHONPATH=src "$PY" -c "
from agentkern.store_compaction import split_drop_count
n, seqs = split_drop_count('qt_session')
tag = '  OK ' if n == 0 else '  !! '
print(tag + ' split-pair: ' + str(n) + ' scrubber drops (expect 0; the 528/delta-349 class)' + ('' if n==0 else ' seqs=' + str(seqs[:12])))
" || echo '  !!  split-pair detector crashed'
echo

echo "=== REMAINING .bak (expect none if cleaned) ==="
find "$SRC" werk/.bak -type f -name '*.bak*' 2>/dev/null | head
echo
echo ">> Step-zero complete. FRONTIER: see werk/FOLLOWUP_*.md baton (s11 wins on conflict)."
echo ">> Then: read the werk/FOLLOWUP_*.md baton for frontier detail + greps."
echo ">> Read the werk/FOLLOWUP_*.md baton for retest expectations + greps."

echo ""
echo "=== INVOKE-CHECK 403 (rollup_summaries, stubbed LLM, tmp DB copy) ==="
PYTHONPATH=src timeout 20 python - << 'PY403'
import shutil, tempfile, traceback
from pathlib import Path
try:
    from agentkern import store_db, store_compaction, compaction
    real = store_db.db_path()
    if not real.exists():
        print("  --  skip (no store on disk yet)"); raise SystemExit(0)
    tmpd = Path(tempfile.mkdtemp(prefix="s11_rollup_"))
    tmp = tmpd / real.name
    shutil.copy2(real, tmp)
    store_db.db_path = lambda: tmp                     # repoint ALL connects
    compaction.summarize_with_llm = (
        lambda model_config, text, on_delta=None, on_pp=None: "stub L2 body (s11)")  # on_pp: patch943
    c = store_db.connect()
    ids = [r[0] for r in c.execute(
        "SELECT s.event_id FROM summaries s JOIN events e ON e.id=s.event_id "
        "WHERE s.level=1 AND s.in_context=1 ORDER BY e.seq LIMIT 2")]
    c.close()
    if len(ids) < 2:
        print("  --  skip (need >=2 standing L1s)"); raise SystemExit(0)
    r = store_compaction.rollup_summaries(ids, {"host": "x", "port": 0},
                                          "qt_session")
    assert "error" not in r, f"rollup error path: {r.get('error')}"
    assert r.get("summary_tokens", 0) > 0, f"no summary_tokens: {r}"
    assert r.get("folded_count", 0) >= 2, f"folded_count: {r}"
    print(f"  OK  rollup_summaries invoked: folded {r['folded_count']}, "
          f"{r['summary_tokens']} tok (tmp DB, real store untouched)")
    shutil.rmtree(tmpd, ignore_errors=True)
except SystemExit:
    pass
except Exception:
    print("  !!  rollup invoke-assert FAILED (the 399 class):")
    traceback.print_exc()
PY403

echo ""
echo "############ SUMMARY ############"
sleep 0.3   # let tee flush
NOK=$(grep -c "^  OK " "$S11LOG" || true)
NBAD=$(grep -c "^  !! " "$S11LOG" || true)
NMISS=$(grep -c "^  ?? " "$S11LOG" || true)
echo "  OK: $NOK   !!: $NBAD   ??: $NMISS"
if [ "$NBAD" -eq 0 ] && [ "$NMISS" -eq 0 ]; then
  echo "✅ ALL GREEN — nothing to paste; proceed with the baton frontier."
else
  echo "❌ ATTENTION — copy from here down and paste to the assistant:"
  grep -E "^  (!!|\?\?) " "$S11LOG"
fi
echo ">> full log saved: $S11LOG (overwritten each run)"

