#!/usr/bin/env bash
# lint.sh - full-tree lint on demand (twin of rldeck's, 198).
# Usage: ./lint.sh [--changed]
set -u
cd "$(git rev-parse --show-toplevel)"
if [ "${1:-}" = "--changed" ]; then
  FILES=$( (git diff --name-only HEAD; git diff --name-only --cached) | sort -u | grep '\.py$' || true)
  [ -z "$FILES" ] && { echo "no changed .py files"; exit 0; }
  echo "== ruff (changed) =="; echo "$FILES" | xargs ruff check
  echo "== black (changed) =="; echo "$FILES" | xargs black --check
else
  echo "== ruff (full) =="; ruff check src agentkern
  echo "== black (full) =="; black --check src agentkern
fi
