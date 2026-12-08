---
name: dev-kit
description: >
  The portable "way of working" for any software project — spec-driven feature
  development via a prompt library, a living APP_OVERVIEW.md, a test graph, and the
  code-review-graph. Use this skill (1) to BOOTSTRAP these four pillars in a project
  that doesn't have them yet ("set up dev-kit / project workflow / scaffold here"),
  and (2) as the REFERENCE for the conventions to follow while doing feature work:
  how to write a feature spec under features-prompts/, when to update APP_OVERVIEW.md,
  and when to refresh the test graph and code graph. (3) It also defines the CLAUDE.md
  that EVERY project folder needs, code or not (books, videos, research, archives):
  use it when a project has no CLAUDE.md or the user asks to add one. Stack-agnostic.
---

# dev-kit — the portable way of working

A project that uses dev-kit has **four pillars** plus **one discipline**. This skill
both *creates* them in a new project and *documents* how to use them day to day.

| Pillar | Artifact | What it is |
|---|---|---|
| 1. Prompt library | `features-prompts/<feature>/` | Spec-driven dev: each feature is a folder with a `_PROGRESS.md` and numbered step prompts |
| 2. App overview | `APP_OVERVIEW.md` | A living architecture doc with a change-history table |
| 3. Test graph | `scripts/test_graph.py` → `TEST_GRAPH.md` | Maps tests↔source, runs the suite, tracks a coverage trend |
| 4. Code graph | `code-review-graph` CLI → `.code-review-graph/graph.db` | A global CLI; an incremental dependency/symbol graph of the repo |

**The discipline:** break every feature into small, independently-testable steps
(2–4 files each), run tests after each step, one commit per step, and after each
coding mission refresh the graphs and the overview. Every feature/phase ends with a
**user-runnable acceptance test**, and completing it ends with a message telling the
user exactly what to check and how.

**Every project has a CLAUDE.md** — software or not. Any folder the user works in as
a project (code, a book, a video, research notes, an archive) has a `CLAUDE.md` at its
root. It is loaded in full at the start of every session, so it is the home for what
must hold in every session: what the project is, the layout, the commands, the
project's standing rules, and what to ask about versus just do. Background facts
stay out of `CLAUDE.md` (in notes or memory, if you use one); a rule the user has had
to repeat belongs in `CLAUDE.md`. Start from `templates/CLAUDE.project.template.md`
(30–80 lines, in the project's working language); a software project also gets the
workflow block from `templates/claude-block.md`. When you start working in a project
that has no `CLAUDE.md`, create it as part of the first task: read the README, the
docs, the folder layout and the project's notes (never invent a command or a
rule), then tell the user in one line that you added it.

**Helpers that come with the method** (installed globally, not per project):
- `~/.claude/hooks/dev-kit-refresh-reminder.sh` — a Stop hook (wired in
  `~/.claude/settings.json`; see the install note below). When source files are newer than `TEST_GRAPH.md` /
  `.code-review-graph/graph.db` it prints a one-line reminder to refresh. It never
  blocks. If it is missing, copy it from this skill's `hooks/` folder
  (`~/.claude/skills/dev-kit/hooks/`).
  Install: copy `hooks/dev-kit-refresh-reminder.sh` to `~/.claude/hooks/`, make it
  executable, and add a Stop hook entry of type "command" pointing at it in
  `~/.claude/settings.json`:
  ```json
  {"hooks": {"Stop": [{"hooks": [
    {"type": "command", "command": "~/.claude/hooks/dev-kit-refresh-reminder.sh"}
  ]}]}}
  ```
- `scripts/step_done.sh` (per project, from `templates/step_done.sh`) — closes a
  step with one command: lint → tests → both graphs → tick `_PROGRESS.md` → commit.

---

## A. Bootstrap a project ("set up dev-kit here")

Run these steps in order. **Detect the stack first**, then adapt.

### 0. Detect the stack
- Look at `package.json` (scripts.test, deps), `requirements.txt`/`pyproject.toml`,
  `go.mod`, etc. Identify: the **test command**, **source dirs**, **test file glob**,
  and whether tests are **colocated** (`foo.test.ts` next to `foo.ts`) or in a
  separate `tests/` dir.
- Prefer `python3` over bare `python`.

A website or web app: the legal steps of `templates/website-legal.md` go into its plan (section B).

### 0.5 Decide where the pillars live (public vs. private)
Ask the user, or infer from the remote, whether the repo is (or will be) **public**.
The specs, overview, roadmap and test graph are internal material and must not be
pushed to a public repo. Three layouts:
- **Private repo** → pillars live in the repo root and are committed (the default).
- **Public repo, with a private folder** → put `features-prompts/`, `APP_OVERVIEW.md`,
  `TEST_GRAPH.md`, `scripts/test_graph.py` and `scripts/step_done.sh` under
  `private/`, add `/private/` to the public `.gitignore`, and `git init` a separate
  repo inside `private/` (backed up to a private remote). In `test_graph.py` set
  `repo_root_depth: 3` and `output_dir: "private"`; in `step_done.sh` set
  `PRIVATE_DIR="private"`. The public `CLAUDE.md` keeps only the stack block and
  points to `private/CLAUDE.full.md` for the workflow.
- **Public repo, nothing to keep** → gitignore the generated artifacts
  (`TEST_GRAPH.md`, `.code-review-graph/`, `scripts/test_history.json`) and keep the
  specs local-only.
Before the **first push** of any repo, confirm the layout with the user.

### 1. Prompt library
- Create `features-prompts/` (reuse an existing `feature-prompts/` if the project
  already has one — don't create a duplicate).
- Copy `templates/_PROGRESS.template.md` and `templates/step.template.md` into a
  `features-prompts/_TEMPLATES/` folder so they're handy. Do not invent a feature.

### 2. App overview
- Create `APP_OVERVIEW.md` from `templates/APP_OVERVIEW.template.md`. Fill the
  sections you can from existing docs (`README.md`, `PROJECT_SUMMARY.md`) and a quick
  scan of the code. Leave a `TODO` marker on anything you can't confirm — never invent
  architecture. Keep it in the project's working language.

### 3. Test graph
- Copy `templates/test_graph.py` to `scripts/test_graph.py`.
- Edit ONLY the `CONFIG` block: pick a `preset` (`pytest` / `vitest` / `go`), set
  `source_dirs` (and `test_dirs` if tests live apart from the code). The `auto`
  mapping handles `test_foo.py`, `foo_test.go` and `foo.test.ts` by itself; put
  integration tests that cover several modules in `MANUAL_MAP`. Then run it once:
  `python3 scripts/test_graph.py` and confirm it produces `TEST_GRAPH.md`.
- A run that does not finish (time limit, a test file that does not load, a Go package
  that does not build) exits non-zero and writes neither the graph nor the history. The
  limit is 1800 s (`--timeout` or `TEST_GRAPH_TIMEOUT`). `--junit <xml>` takes the
  numbers from a run that already finished. pytest and vitest report through JUnit, go
  through its text output; if you replace `test_cmd` with a command that cannot take
  the report flags (jest, `npm test`), set `"junit_args": []` in `CONFIG`.

### 4. Code graph
- `code-review-graph` is an optional third-party CLI; every step works without it. Confirm the CLI exists: `command -v code-review-graph`. If present, build it:
  `code-review-graph build` (run from the repo root). If absent, skip and note it.
- Do **not** run `code-review-graph install` (it adds its own hooks and an MCP
  server) unless the user asks for it.

### 5. Step closer
- Copy `templates/step_done.sh` to `scripts/step_done.sh`, `chmod +x`, and edit ONLY
  its CONFIG block (lint/format/test commands, `JUNIT_FLAG`, `PRIVATE_DIR` if 0.5 chose
  the split). `JUNIT_FLAG` hands the step's own test run to the test graph, so the suite
  runs once; its default is pytest's, and the comment above it gives the value for other
  stacks. Verify with `scripts/step_done.sh 1 "test" --dry-run` (touches nothing).

### 6. Project CLAUDE.md
- If the project has no `CLAUDE.md`, create it from `templates/CLAUDE.project.template.md`
  (what it is, layout, commands, standing rules, ask-or-act).
- Then append a short **stack block**: the exact test command, where the test graph +
  overview live, and the per-step workflow. Use `templates/claude-block.md` as the
  starting text and fill in the real commands.

### 7. Report
- Tell the user exactly what was created and the one command to refresh everything.

---

## B. Conventions to follow during feature work

### Writing a feature spec (the prompt library)
When the user asks for a non-trivial feature:
1. Create `features-prompts/<feature_slug>/`.
2. Write `_PROGRESS.md` (see `templates/_PROGRESS.template.md`): a summary, the
   high-level goal, **decisions made with the user + the date**, a
   `Pending (0/N completed)` checklist naming the numbered step files, and a
   **מבחן הצלחה / Acceptance test** section — 3–6 checks the USER can run
   personally (exact commands / clicks + the expected observable result), not
   just "tests pass". If the project has a roadmap of phases, every phase must
   have such a section (in the roadmap or in its `_PROGRESS.md`).
3. Write one `NN_<step>.md` per step (see `templates/step.template.md`): goal · files
   to change · current state (with line refs) · required change (with code) · tests ·
   success criteria · commit message. Each step touches 2–4 files and is independently
   testable.
4. Execute steps one at a time. After each: `scripts/step_done.sh <n> "<commit msg>"`
   (runs tests, refreshes both graphs, ticks the box in `_PROGRESS.md`, commits). If
   the project has no `step_done.sh`, do the same by hand: run tests, refresh graphs,
   tick the box, commit. Commit without being asked — the method says one commit per
   step.
5. **On completing the last step of a feature/phase — the closing message is
   mandatory.** Tell the user, in the project's working language: (a) the phase is
   done, (b) what the acceptance test is, and (c) exactly how to run each check —
   copy-pasteable commands / UI steps and the expected result for each. Never end a
   phase with only "all tests pass"; the user must be able to verify the outcome
   themselves without reading the spec files.

### A website project: legal cover is part of the build
Any project that builds a website or web app real people will use (public, a pilot for
friends, a client's site) gets, before its first deploy, three steps in its feature spec:
**the legal checklist** (every duty with its source, met or gap), **accessibility** (an axe
audit of every route, the fixes, and an `/accessibility` statement), and **terms of use and
the privacy notice** (checked against the code, versioned). Each with acceptance checks.
Plan them without being asked; a standing rule. The steps, the
Israeli laws to check (Israel-specific; replace with your own jurisdiction) and the acceptance checks: `templates/website-legal.md`. Claude is not
a lawyer: the texts are drafts, and a lawyer reviews them before the public opening.

### After every coding mission (when source files changed)
1. **Code graph** — `code-review-graph update` (incremental, fast).
   After a `git reset --hard`, a revert or a branch switch that deleted files, run
   `code-review-graph build` instead: `update` leaves ghost nodes for deleted files.
2. **Test graph** — add/update tests, then `python3 scripts/test_graph.py`.
3. **APP_OVERVIEW.md** — if the change touches features/models/endpoints/workflow/
   architecture: add a row to the change-history table, update the relevant sections,
   bump the "last updated" date. Skip only for pure internal refactors/bugfixes/tests.

Skip the graph/overview updates only when **no** source files were touched.
`step_done.sh` does 1 and 2 for you; the Stop hook reminds you if you forgot.

---

## Files in this skill
- `templates/_PROGRESS.template.md` — the feature progress/spec file
- `templates/step.template.md` — one numbered step prompt
- `templates/APP_OVERVIEW.template.md` — the living architecture doc skeleton
- `templates/test_graph.py` — stack-agnostic test graph (pick a preset, edit CONFIG)
- `templates/step_done.sh` — one-command step closer (edit CONFIG)
- `templates/CLAUDE.project.template.md` — the CLAUDE.md every project gets (code or not)
- `templates/claude-block.md` — the per-project CLAUDE.md workflow block (software)
- `templates/website-legal.md` — the legal steps every website project gets (checklist, accessibility, terms and privacy)
