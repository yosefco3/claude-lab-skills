#!/usr/bin/env bash
# step_done.sh — close one dev-kit step with a single command:
#   lint → tests → test graph → code graph → tick the step in _PROGRESS.md → commit.
#
# usage:  scripts/step_done.sh <step-number> "<commit message>"   [--dry-run]
#         FEATURE=<dir under features-prompts> scripts/step_done.sh 3 "feat: ..."
#
# Edit ONLY the CONFIG block. Everything below it is generic.
set -euo pipefail

# ─────────────────────────── CONFIG (edit per project) ───────────────────────────
LINT_CMD=""                              # e.g. "ruff check ." / "pnpm lint" / "go vet ./..."
FMT_CHECK_CMD=""                         # e.g. "test -z \"\$(gofmt -l .)\"" / "ruff format --check ."
TEST_CMD="python3 -m pytest -q"          # the project's full suite
TEST_GRAPH="scripts/test_graph.py"       # path from the repo root; "" to skip
# TEST_CMD's flag for a JUnit report. It is added to the END of TEST_CMD, and the test
# graph reads that report, so the suite runs once. "" → the graph runs the suite itself.
#   pytest: "--junitxml="
#   vitest: "--reporter=default --reporter=junit --outputFile.junit="
#   go, jest, or a TEST_CMD that does not end with the test runner: ""
JUNIT_FLAG="--junitxml="
FEATURES_DIR="features-prompts"          # where _PROGRESS.md files live
PRIVATE_DIR=""                           # public/private split: e.g. "private" (its own git repo)
PUSH=0                                   # default 0 (no push); set PUSH=1 to push after the commit
GIT_USER=""                              # optional: "name <email>" for the commit author
CO_AUTHOR="Co-Authored-By: Claude <noreply@anthropic.com>"
# ──────────────────────────────────────────────────────────────────────────────────

cd "$(git rev-parse --show-toplevel)"
DRY=0
for a in "$@"; do [ "$a" = "--dry-run" ] && DRY=1; done
set -- "${@/--dry-run/}"
N="${1:?step number required}"; MSG="${2:?commit message required}"
NN=$(printf "%02d" "$N")
[ -n "$PRIVATE_DIR" ] && FEATURES_DIR="$PRIVATE_DIR/$FEATURES_DIR"

say() { printf '▶ %s\n' "$*"; }
run() { say "$*"; [ "$DRY" = 1 ] || bash -c "$*"; }

# 1. quality gates — any failure aborts before anything is touched
[ -n "$FMT_CHECK_CMD" ] && run "$FMT_CHECK_CMD"
[ -n "$LINT_CMD" ] && run "$LINT_CMD"
GRAPH_ARGS=""
if [ -n "$TEST_GRAPH" ] && [ -n "$JUNIT_FLAG" ]; then
  # a new file outside the repo: never a stale report, and `git add -A` cannot pick it up
  REPORT="$(mktemp)"; trap 'rm -f "$REPORT"' EXIT
  QREPORT="$(printf '%q' "$REPORT")"      # both commands go through `bash -c`
  TEST_CMD="$TEST_CMD $JUNIT_FLAG$QREPORT"
  GRAPH_ARGS="--junit $QREPORT"
fi
run "$TEST_CMD"   # a failed run stops the script here, before the graph

# 2. graphs
if [ -n "$TEST_GRAPH" ]; then
  [ -n "$PRIVATE_DIR" ] && [ ! -f "$TEST_GRAPH" ] && TEST_GRAPH="$PRIVATE_DIR/$TEST_GRAPH"
  run "python3 $TEST_GRAPH $GRAPH_ARGS >/dev/null"
fi
if command -v code-review-graph >/dev/null 2>&1; then
  run "code-review-graph update >/dev/null 2>&1 || true"
fi

# 3. find the feature: $FEATURE, else the oldest spec that still has open steps,
#    else the newest spec.
pick_feature() {
  local d
  for d in $(ls -d "$FEATURES_DIR"/*/ 2>/dev/null | LC_ALL=C sort); do
    [ -f "$d/_PROGRESS.md" ] || continue
    if grep -oE 'Pending \([0-9]+/[0-9]+ completed\)' "$d/_PROGRESS.md" \
       | awk -F'[(/ ]' '{ exit ($3 < $4) ? 0 : 1 }'; then echo "$d"; return; fi
  done
  ls -d "$FEATURES_DIR"/*/ 2>/dev/null | LC_ALL=C sort | tail -1
}
F="${FEATURE:+$FEATURES_DIR/$FEATURE/}"; F="${F:-$(pick_feature)}"; F="${F%/}"
P="$F/_PROGRESS.md"
[ -f "$P" ] || { echo "no _PROGRESS.md found under $FEATURES_DIR" >&2; exit 1; }

# 4. tick the step and refresh the "Pending (x/N completed)" counter.
#    Accepts "3. `03_foo.md`", "3. ⬜ `03_foo.md`" and "3. ✅ `03_foo.md`".
if [ "$DRY" = 0 ]; then
  sed -i -E "s/^$N\. (⬜ )?\`${NN}_/$N. ✅ \`${NN}_/" "$P"
fi
DONE=$(grep -cE '^[0-9]+\. ✅ `' "$P" || true)
TOTAL=$(grep -cE '^[0-9]+\. (✅ |⬜ )?`[0-9]+_' "$P" || true)
if [ "$DRY" = 0 ]; then
  sed -i -E "s/^(## ⏳ Pending \()[0-9]+\/[0-9]+( completed\))/\1$DONE\/$TOTAL\2/" "$P"
fi
say "ticked step $N in $P → $DONE/$TOTAL"
[ "$DRY" = 1 ] && { say "dry run: nothing committed"; exit 0; }

# 5. commit (private repo first, if any), then the main repo
git_commit() {  # $1=dir
  local who=()
  [ -n "$GIT_USER" ] && who=(-c "user.name=${GIT_USER%% <*}" -c "user.email=${GIT_USER#*<}" )
  [ -n "$GIT_USER" ] && who[3]="${who[3]%>}"
  git -C "$1" add -A
  git -C "$1" "${who[@]}" commit -q -m "$MSG" -m "$CO_AUTHOR" || true
}
[ -n "$PRIVATE_DIR" ] && [ -d "$PRIVATE_DIR/.git" ] && git_commit "$PRIVATE_DIR"
git_commit .
[ "$PUSH" = 1 ] && git push -q
echo "step $N done ($DONE/$TOTAL): $(git log --oneline | head -1)"
