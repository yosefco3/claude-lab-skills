#!/usr/bin/env bash
# dev-kit Stop hook — reminder only, NEVER blocks.
#
# Fires on Stop. If the current project is a dev-kit project AND source files
# changed more recently than the auto-generated graphs, it prints a one-line
# reminder (as a Stop systemMessage) to refresh the graphs + APP_OVERVIEW.
# Otherwise it stays silent. Always exits 0 — a reminder, not a gate.

# Consume stdin so the producer never gets SIGPIPE (we don't need the payload).
cat >/dev/null 2>&1 || true

# --- 1. dev-kit project? (else silent) -------------------------------------
[ -d .code-review-graph ] || [ -f TEST_GRAPH.md ] || [ -f APP_OVERVIEW.md ] || exit 0

# --- 2. is any source file newer than the generated artifacts? -------------
# Compare against the artifacts that exist; if none exist we can't judge → quiet.
artifacts=()
[ -f TEST_GRAPH.md ] && artifacts+=("TEST_GRAPH.md")
[ -f .code-review-graph/graph.db ] && artifacts+=(".code-review-graph/graph.db")
[ ${#artifacts[@]} -eq 0 ] && exit 0

# A source file is any tracked code extension, excluding vendored dirs and *.md.
# `-print -quit` stops at the first hit, so this stays cheap even on big trees.
newer_than() {
  find . \
    \( -path './node_modules' -o -path './.git' -o -path './venv' \
       -o -path './.venv' -o -path './dist' -o -path './build' \
       -o -path '*/node_modules' -o -path '*/.git' -o -path '*/__pycache__' \
       -o -path '*/.venv' -o -path '*/venv' -o -path '*/dist' \
       -o -path '*/build' -o -path '*/.next' -o -path '*/target' \
       -o -path '*/coverage' \) -prune -o \
    -type f \( \
      -name '*.py' -o -name '*.js' -o -name '*.jsx' -o -name '*.ts' \
      -o -name '*.tsx' -o -name '*.go' -o -name '*.rs' -o -name '*.java' \
      -o -name '*.rb' -o -name '*.php' -o -name '*.c' -o -name '*.h' \
      -o -name '*.cpp' -o -name '*.cs' -o -name '*.swift' -o -name '*.kt' \
      -o -name '*.vue' -o -name '*.svelte' -o -name '*.sql' \
    \) -newer "$1" -print -quit 2>/dev/null
}

stale=0
for a in "${artifacts[@]}"; do
  if [ -n "$(newer_than "$a")" ]; then
    stale=1
    break
  fi
done

[ "$stale" -eq 0 ] && exit 0

# --- 3. emit a concise, non-blocking reminder ------------------------------
printf '%s' '{"systemMessage":"📊 dev-kit: source files changed since the graphs were last refreshed. Before wrapping up: `code-review-graph update`, `python3 scripts/test_graph.py`, and update APP_OVERVIEW.md if features/models/endpoints/architecture changed."}'
exit 0
