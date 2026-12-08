# claude-lab-skills

Public repository (github.com/yosefco3/claude-lab-skills): three Claude Code skills shared with
other people, copied from the owner's `~/.claude/skills/` and cleaned of personal details.
The working copies stay in `~/.claude/skills/`; this repo is the published copy.

## Layout
- `skills/cross-model/` – a second, non-Claude model for plan review and spec builds
- `skills/youtube-watch/` – watch, transcribe and summarize videos
- `skills/dev-kit/` – the spec-driven way of working (prompt library, overview, test graph)
- `README.md`, `LICENSE` (MIT), `NOTICE.md` (upstream credits)

## Rules
- Nothing personal goes in: no names of private projects or clients, no home paths, no keys,
  no machine-specific notes, no references to skills that are not public.
- Before every push, search the tree for those and read the diff.
- To update a skill here: copy the changed files from `~/.claude/skills/<name>/`, re-apply the
  cleaning (compare with `git diff`), then commit.
- No tests or build step; check scripts with `bash -n` and `python3 -m py_compile`.

## Ask or act
- Ask before adding another skill to this repo or changing its licence.
- Just do it: wording fixes, dependency notes, syncing an already published skill.
