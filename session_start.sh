#!/usr/bin/env bash
# session_start.sh — checkout hygiene, three gated phases:
#   1) GIT: show state (renames detected), stage -A, commit
#   2) CLEAN: delete .bak stack (only after a verified clean commit)
#   3) VERIFY: key files + §11 reconcile, copy-paste ready
# Usage: ./session_start.sh ["commit message"]   (msg optional; prompts if absent)
set -u
ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT" || { echo "not a git repo"; exit 1; }
SRC="src/dev_center"
ARG_MSG="${1:-}"

pause() { read -rp "$1 [y/N] " a; [ "$a" = "y" ] || [ "$a" = "Y" ]; }

echo "############################################"
echo "# PHASE 1 — GIT"
echo "############################################"
echo "--- current state (rename-aware) ---"
git status -sb
echo
echo "--- staged-rename preview (git detects R after add) ---"
git add -A -n 2>/dev/null
echo
DIRTY=$(git status --porcelain | wc -l)
if [ "$DIRTY" -eq 0 ]; then
  echo ">> Tree already CLEAN. Skipping to cleanup."
else
  echo "--- diff stat (HEAD) ---"
  git diff --stat HEAD
  echo
  echo ">> $DIRTY path(s) uncommitted. NOTE: a 'D old / ?? new' pair is a RENAME,"
  echo ">> not a loss — git add -A records it as R. Safe to commit."
  if pause ">> Stage ALL (git add -A) and commit?"; then
    git add -A
    echo "--- what WILL be committed (R=rename, M=mod, A=add, D=delete) ---"
    git status -s
    echo
    MSG="$ARG_MSG"
    if [ -z "$MSG" ]; then read -rp ">> Commit message: " MSG; fi
    [ -z "$MSG" ] && MSG="session checkout: stage working tree"
    git commit -m "$MSG" || { echo "!! commit failed — STOPPING (no cleanup)"; exit 1; }
    echo ">> committed."
  else
    echo "!! Declined. Cleanup is UNSAFE with uncommitted work. STOPPING."
    exit 0
  fi
fi
echo
DIRTY2=$(git status --porcelain | grep -v '^??' | wc -l)
if [ "$DIRTY2" -ne 0 ]; then
  echo "!! Tracked files still modified after commit — STOPPING (no cleanup)."
  git status -sb; exit 1
fi
echo ">> Clean (no modified tracked files). Proceeding."
echo

echo "############################################"
echo "# PHASE 2 — CLEANUP (.bak stack)"
echo "############################################"
mapfile -t BAKS < <(find "$SRC" -name '*.bak' 2>/dev/null)
if [ "${#BAKS[@]}" -eq 0 ]; then
  echo ">> No .bak files."
else
  echo ">> ${#BAKS[@]} .bak files:"
  printf '   %s\n' "${BAKS[@]}"
  echo
  if pause ">> Delete ALL ${#BAKS[@]} .bak files?"; then
    find "$SRC" -name '*.bak' -delete; echo ">> deleted."
  else
    echo ">> kept (your choice)."
  fi
fi
echo

echo "############################################"
echo "# PHASE 3 — VERIFY (paths + §11 reconcile)"
echo "############################################"
echo "=== GIT ==="; git log --oneline -3; git status -sb; echo
echo "=== KEY FILES (exists? lines) ==="
for f in \
  docs/roadmaps/ROADMAP_V8.md docs/read_first_dev.md patches/README_patches.md \
  "$SRC/core/session_store.py" "$SRC/core/tool_registry.py" "$SRC/core/ai_client.py" \
  "$SRC/core/skills.py" "$SRC/core/debug.py" "$SRC/core/compaction.py" \
  "$SRC/ui_qt/agent_controller.py" "$SRC/ui_qt/main_window.py" \
  "$SRC/ui_qt/components/token_inspector.py" "$SRC/ui_qt/assets/chat_render.js" ; do
  if [ -f "$f" ]; then printf "  OK  %5s  %s\n" "$(wc -l < "$f")" "$f"
  else                 printf "  ??  %5s  %s\n" "-" "$f"; fi
done
echo
echo "=== §11 RECONCILE (on-disk presence, not just file existence) ==="
SS="$SRC/core/session_store.py"; TR="$SRC/core/tool_registry.py"
chk()  { if grep -q "$2" "$3" 2>/dev/null; then echo "  OK  $1"; else echo "  !!  MISSING: $1"; fi; }
chkn() { if grep -q "$2" "$3" 2>/dev/null; then echo "  !!  UNEXPECTED: $1"; else echo "  OK  $1"; fi; }
chk  "schema user_version=30"     "_set_user_version(conn, 30)" "$SS"
chk  "drop_turns"                 "def drop_turns"              "$SS"
chk  "delete_turns"               "def delete_turns"            "$SS"
chk  "_delete_eligible"           "def _delete_eligible"        "$SS"
chk  "collect_dropped"            "def collect_dropped"         "$SS"
chk  "context_manifest"           "def context_manifest"        "$SS"
chk  "full_tokens"                "full_tokens"                 "$SS"
chk  "skill_span_id"              "skill_span_id"               "$SS"
chk  "set_turn_status_range"      "def set_turn_status_range"   "$SS"
chk  "tool_result_ids_in_span"    "def tool_result_ids_in_span" "$SS"
chk  "DropTurnsTool"              "class DropTurnsTool"         "$TR"
chk  "CollectDroppedTool"         "class CollectDroppedTool"    "$TR"
chkn "delete_turns NOT agent tool (L3 UI-only)" "class DeleteTurnsTool" "$TR"
chkn "tokens_folded still absent (§8-C3 unbuilt)" "tokens_folded"       "$SS"
echo
echo "=== KEPT PROBES (leak-probe 236) ==="
grep -rn "leak-probe" "$SRC/ui_qt/assets/chat_render.js" 2>/dev/null
echo
echo "=== REMAINING .bak (expect none if cleaned) ==="
find "$SRC" -name '*.bak' 2>/dev/null | head
echo
echo ">> Step-zero complete. Frontier = topmost unbuilt §8 item (A4 skill-body lifecycle)."
