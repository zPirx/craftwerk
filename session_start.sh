#!/usr/bin/env bash
# session_start.sh (V9) — checkout hygiene, three gated phases:
#   1) GIT  2) CLEAN .bak  3) VERIFY (paths + §11 reconcile via IMPORT-asserts)
# Reconcile imports the moved store_* families (322-326) so re-export shims are
# tested, not file-local greps (the V8 script gave 6 false MISSINGs post-decomp).
set -u
ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT" || { echo "not a git repo"; exit 1; }
SRC="src/dev_center"
ARG_MSG="${1:-}"
pause() { read -rp "$1 [y/N] " a; [ "$a" = "y" ] || [ "$a" = "Y" ]; }

echo "############ PHASE 1 — GIT ############"
git status -sb; echo
git add -A -n 2>/dev/null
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
mapfile -t BAKS < <(find "$SRC" -name '*.bak' 2>/dev/null)
if [ "${#BAKS[@]}" -eq 0 ]; then echo ">> No .bak files."
else
  printf '   %s\n' "${BAKS[@]}"
  if pause ">> Delete ALL ${#BAKS[@]} .bak?"; then find "$SRC" -name '*.bak' -delete; echo ">> deleted."
  else echo ">> kept."; fi
fi
echo

echo "############ PHASE 3 — VERIFY (paths + §11 reconcile) ############"
echo "=== GIT ==="; git log --oneline -3; git status -sb; echo
echo "=== KEY FILES (exists? lines) ==="
for f in \
  docs/roadmaps/ROADMAP_V9.md docs/read_first_dev.md patches/README_patches.md \
  "$SRC/core/session_store.py" "$SRC/core/store_cleanup.py" "$SRC/core/store_compaction.py" \
  "$SRC/core/store_skills.py" "$SRC/core/store_files.py" "$SRC/core/git_tools.py" \
  "$SRC/core/tool_registry.py" "$SRC/core/ai_client.py" "$SRC/core/skills.py" \
  "$SRC/core/debug.py" "$SRC/core/compaction.py" \
  "$SRC/ui_qt/agent_controller.py" "$SRC/ui_qt/shared/threads.py" "$SRC/ui_qt/bridge.py" \
  "$SRC/ui_qt/chat_replay_manager.py" "$SRC/core/file_tree_state.py" \
  "$SRC/ui_qt/main_window.py" "$SRC/ui_qt/components/token_inspector.py" \
  "$SRC/ui_qt/assets/chat_render.js" ; do
  if [ -f "$f" ]; then printf "  OK  %5s  %s\n" "$(wc -l < "$f")" "$f"
  else                 printf "  ??  %5s  %s\n" "-" "$f"; fi
done
echo
echo "=== §11 RECONCILE (import-asserts — tests shims, not file-local greps) ==="
PYTHONPATH=src python - <<'PY'
import importlib, sys
ok = lambda m: print(f"  OK  {m}")
bad = lambda m: print(f"  !!  {m}")
def has(modname, *names):
    try: mod = importlib.import_module(modname)
    except Exception as e: 
        for n in names: bad(f"{modname}.{n}  (import FAILED: {e})")
        return
    for n in names:
        (ok if hasattr(mod, n) else bad)(f"{modname}.{n}")
# spine + shims: every store_* family name must resolve THROUGH session_store (shim)
has("dev_center.core.session_store",
    "connect","append_event","next_seq",
    "drop_turns","delete_turns","_delete_eligible","collect_dropped","context_manifest",
    "set_turn_status_range","tool_result_ids_in_span",
    "save_finding","loaded_files_in_context","rollup_summaries","load_active_context")
# families exist as real modules too
has("dev_center.core.store_cleanup","drop_turns","delete_turns","context_manifest")
has("dev_center.core.store_compaction","load_active_context","rollup_summaries")
has("dev_center.core.store_skills","tool_result_ids_in_span")
has("dev_center.core.store_files","save_finding","loaded_files_in_context")
# Phase-D homes
has("dev_center.core.git_tools","commit_edit","ensure_repo")
has("dev_center.ui_qt.shared.threads",
    "_StoreScanThread","_IdleCompactionThread","_L2RollupThread","_TokenCountThread")  # 327
has("dev_center.ui_qt.chat_replay_manager","chat_history_to_js")
has("dev_center.core.file_tree_state","dir_state","selected_files")
# controller shim for the moved threads (327)
import dev_center.ui_qt.agent_controller as ac
import dev_center.ui_qt.shared.threads as th
for n in ("_IdleCompactionThread","_L2RollupThread","_TokenCountThread"):
    (ok if getattr(ac,n,None) is getattr(th,n) else bad)(f"agent_controller shim -> threads.{n}")
# 328: dead methods gone
src = open("src/dev_center/ui_qt/agent_controller.py").read()
for n in ("_dedup_skill_bodies_in_store","_dedup_reread_in_store"):
    (bad if n in src else ok)(f"328 swept: {n} ABSENT")
# tool_registry: agent cleanup tools present, delete_turns NOT a tool (L3 UI-only)
has("dev_center.core.tool_registry","DropTurnsTool","CollectDroppedTool")
import dev_center.core.tool_registry as tr
(bad if hasattr(tr,"DeleteTurnsTool") else ok)("delete_turns NOT agent tool (L3 UI-only)")
PY
echo
echo "=== SCHEMA user_version (expect 31, patch282 chat_turns.path) ==="
grep -rnE "_set_user_version\(conn, 31\)|user_version = 31|PRAGMA user_version = 31" "$SRC/core/" 2>/dev/null | head -3 \
  || echo "  !!  schema bump line not found — grep manually"
echo
echo "=== NEGATIVE checks (still-unbuilt — expect NOT present) ==="
grep -q "tokens_folded" "$SRC/core/session_store.py" 2>/dev/null \
  && echo "  !!  UNEXPECTED tokens_folded (§8-C3 was unbuilt)" || echo "  OK  tokens_folded still absent (§8-C3)"
[ -f "$SRC/core/store_db.py" ] \
  && echo "  !!  store_db.py EXISTS — frontier may be DONE, update §8-D" || echo "  OK  store_db.py absent (= the FRONTIER, §8-D)"
[ -f "$SRC/core/skills/context-cleanup/SKILL.md" ] \
  && echo "  ..  context-cleanup SKILL.md exists (A5 may be done)" || echo "  OK  context-cleanup SKILL.md absent (A5 still owed)"
echo
echo "=== KEPT PROBES (leak-probe 236) ==="
grep -rn "leak-probe" "$SRC/ui_qt/assets/chat_render.js" 2>/dev/null | head -1
echo
echo "=== REMAINING .bak (expect none if cleaned) ==="
find "$SRC" -name '*.bak' 2>/dev/null | head
echo
echo ">> Step-zero complete. Frontier: store_db.py base-module extraction (§8-D, kills"
echo ">> the store_* bottom-import cycle). A5 context-cleanup SKILL.md still owed (Phase A)."

echo "=== INVOKE-CHECK (337: call keystones, assert invariant — not just import) ==="
PYTHONPATH=src python3 -c "
from dev_center.core.session_store import context_manifest, loaded_files_in_context
m = context_manifest('qt_session')
a = [i for i in m if i.get('kind')=='turn' and i.get('in_assembler')]
tok = sum(int(i.get('tokens') or 0) for i in a)
assert tok > 0, 'FAIL: context_manifest in_assembler tokens=0 (the 335 class — _message_from_row/_toks unbound)'
print(f'  OK  context_manifest: {len(a)} in_assembler, {tok} tok')
f = loaded_files_in_context('qt_session')
assert f is not None, 'FAIL: loaded_files_in_context raised/None (the 336 class — _current_seq_value unbound)'
print(f'  OK  loaded_files_in_context: {len(f)} rows')
" || echo '  !!  INVOKE-CHECK FAILED — an extracted fn resolves as a name but raises on call (329/326 class)'
