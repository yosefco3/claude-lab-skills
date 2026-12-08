## Way of working (dev-kit)

This project follows the **dev-kit** method. Pillars:
- **Prompt library** — features are specced under `features-prompts/<feature>/`
  (`_PROGRESS.md` + numbered step files). See `~/.claude/skills/dev-kit`.
- **App overview** — `APP_OVERVIEW.md` is a living doc; keep it current.
- **Test graph** — `python3 scripts/test_graph.py` regenerates `TEST_GRAPH.md`.
- **Code graph** — `code-review-graph update` refreshes `.code-review-graph/`
  (`build` instead of `update` after a reset/revert that deleted files).

### Stack commands
- Run: `<DEV_CMD>`
- Tests: `<TEST_CMD>`
- Close a step: `scripts/step_done.sh <n> "<commit message>"` (lint → tests → graphs →
  tick `_PROGRESS.md` → commit)

### Per-feature workflow
1. Spec the feature under `features-prompts/<slug>/` (small steps, 2–4 files each,
   plus a user-runnable acceptance test in `_PROGRESS.md`).
2. Execute one step at a time → `scripts/step_done.sh <n> "<msg>"` (one commit per step).
3. After each coding mission (source changed): `code-review-graph update`,
   `python3 scripts/test_graph.py`, and update `APP_OVERVIEW.md` if features/models/
   endpoints/workflow/architecture changed.
4. On the last step of a feature/phase, the closing message tells the user how to run
   the acceptance test (commands + expected result).

<!-- Public repo? Keep this block in private/CLAUDE.full.md and leave only the stack
     commands here. Internal docs (specs, overview, test graph) never go public. -->
