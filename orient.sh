#!/usr/bin/env bash
# orient.sh — session step-zero. Prints WHERE everything is so Claude never
# guesses a path again. Run from anywhere in the repo; paste the whole output.
set -u
ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT" || exit 1
SRC="src/dev_center"

echo "=== REPO ROOT ==="; echo "$ROOT"; echo

echo "=== GIT STATE (HEAD durable? tree clean?) ==="
git log --oneline -3
git status -sb
echo

echo "=== KEY FILES (exists? line count) ==="
for f in \
  docs/roadmaps/ROADMAP_V8.md \
  docs/read_first_dev.md \
  patches/README_patches.md \
  "$SRC/core/session_store.py" \
  "$SRC/core/tool_registry.py" \
  "$SRC/core/ai_client.py" \
  "$SRC/core/skills.py" \
  "$SRC/core/debug.py" \
  "$SRC/core/compaction.py" \
  "$SRC/ui_qt/agent_controller.py" \
  "$SRC/ui_qt/main_window.py" \
  "$SRC/ui_qt/components/token_inspector.py" \
  "$SRC/ui_qt/assets/chat_render.js" ; do
  if [ -f "$f" ]; then printf "  OK  %5s  %s\n" "$(wc -l < "$f")" "$f"
  else                 printf "  ??  %5s  %s\n" "-" "$f"; fi
done
echo

echo "=== SCHEMA user_version (expect 30) ==="
grep -rn "_set_user_version(conn, " "$SRC/core/session_store.py" | tail -1
echo

echo "=== STRAY .bak FILES (should be none on a clean tree) ==="
find "$SRC" -name '*.bak' | head -20
echo

echo "=== KEPT PROBES (leak-probe 236 / any green-probe) ==="
grep -rn "leak-probe\|green-probe" "$SRC/ui_qt" 2>/dev/null | grep -v '\.bak:' | grep -v '__pycache__' | head
echo

echo "=== DIRECTORY MAP (2 levels under src) ==="
find "$SRC" -maxdepth 2 -type d | sort
echo
echo "Next: open docs/roadmaps/ROADMAP_V8.md, run its §11 reconcile block,"
echo "then take the topmost unbuilt item in §8 BUILD ORDER as the frontier."
