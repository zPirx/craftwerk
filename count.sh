bash <<'EOF'
cd "$(git rev-parse --show-toplevel)" || exit 1
echo "=== craftwerk codebase size (git-tracked .py, gitignore-respected) ==="
echo "repo: $(pwd)"
echo

# git ls-files = exactly the tracked set (gitignore already applied).
# Exclude patches/ and tests/ per 'real codebase'. Add *.py only.
mapfile -t FILES < <(git ls-files '*.py' | grep -v -E '^(patches/|tests/)')

total_phys=0
total_logical=0
total_files=0

for f in "${FILES[@]}"; do
    [ -f "$f" ] || continue
    phys=$(wc -l < "$f")
    # logical = non-blank AND not a full-line comment (strip leading ws, drop '' and '#...')
    logical=$(grep -c -E '^[[:space:]]*[^[:space:]#]' "$f")
    total_phys=$((total_phys + phys))
    total_logical=$((total_logical + logical))
    total_files=$((total_files + 1))
done

# per-top-dir breakdown
echo "--- by top-level dir ---"
declare -A d_phys d_log d_files
for f in "${FILES[@]}"; do
    [ -f "$f" ] || continue
    top="${f%%/*}"
    [ "$top" = "$f" ] && top="(root)"
    p=$(wc -l < "$f")
    l=$(grep -c -E '^[[:space:]]*[^[:space:]#]' "$f")
    d_phys[$top]=$(( ${d_phys[$top]:-0} + p ))
    d_log[$top]=$(( ${d_log[$top]:-0} + l ))
    d_files[$top]=$(( ${d_files[$top]:-0} + 1 ))
done
printf "%-14s %8s %10s %8s\n" "dir" "files" "physical" "code"
for k in $(printf '%s\n' "${!d_phys[@]}" | sort); do
    printf "%-14s %8d %10d %8d\n" "$k" "${d_files[$k]}" "${d_phys[$k]}" "${d_log[$k]}"
done

echo
echo "--- top 10 files by physical lines ---"
for f in "${FILES[@]}"; do [ -f "$f" ] && echo "$(wc -l < "$f") $f"; done | sort -rn | head -10

echo
echo "=== TOTALS ==="
printf "files:            %d\n" "$total_files"
printf "physical lines:   %d\n" "$total_phys"
printf "code lines:       %d  (non-blank, non-comment)\n" "$total_logical"
echo "(gitignore respected via git ls-files; patches/ + tests/ excluded)"
EOF
