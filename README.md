# claude-lab-skills

Three skills for [Claude Code](https://claude.com/claude-code) that we use every day,
published so friends can set up the same way of working. Each skill is a folder with a
`SKILL.md` and, where needed, scripts.

| Skill | What it does |
|---|---|
| [`cross-model`](skills/cross-model) | Brings a second, non-Claude model into the work. It critiques a plan read-only before anything is built, or implements a frozen spec while Claude reviews the diff. Works with any provider that serves an Anthropic-compatible endpoint (we use DeepSeek), a local Ollama model, or another Claude model. |
| [`youtube-watch`](skills/youtube-watch) | Watches, transcribes and summarizes YouTube videos and local video files. Economy mode uses captions or a local Whisper transcript plus a few still frames; full mode lets Gemini watch the whole video. |
| [`dev-kit`](skills/dev-kit) | A spec-driven way of working on any codebase: feature specs as small tested steps, a living architecture overview, a test graph, and one command that closes a step. |

## Install

Copy the skill folders you want into `~/.claude/skills/`:

```bash
git clone https://github.com/yosefco3/claude-lab-skills
cp -r claude-lab-skills/skills/cross-model ~/.claude/skills/
```

Start a new Claude Code session; the skill is listed and Claude loads it when a request matches.

## What each skill needs

**cross-model**: the Claude Code CLI, bash, python3, curl, git. One profile file per model
under `~/.config/cross-model/profiles/` (mode 600); you type the provider key into that file
yourself. A cloud profile sends that provider every prompt and every file the model reads, so
never run it in a folder that holds keys. Developed on Linux.

**youtube-watch**: python3 with `venv`, `yt-dlp`, `ffmpeg`/`ffprobe`. The local transcript
installs `faster-whisper` into its own venv on first use (about 1 GB, CPU only). Full mode
needs a Gemini API key (`GEMINI_API_KEY`) and sends the video URL and your question to
Google's Gemini API; economy mode sends nothing to a model provider.

**dev-kit**: git, bash, python3 and your project's test runner. `code-review-graph` is
optional. The step-closing script uses GNU `sed`, so it is Linux-first. The website legal
checklist in `templates/website-legal.md` refers to Israeli law; replace it for another
jurisdiction.

## Related

- [claude-model-router](https://github.com/yosefco3/claude-model-router): a plugin that sends
  reading, searching and mechanical edits to cheaper subagents. The biggest token saver we use.
- [claude-weekly-checks](https://github.com/yosefco3/claude-weekly-checks): one scheduled task
  that runs recurring checks (security scan of agent instruction files, skill audit).
- The "grilling" skill we use to stress-test a plan before building is Matt Pocock's:
  [mattpocock/skills](https://github.com/mattpocock/skills/tree/main/skills/productivity/grilling).

## Licence and credits

MIT, see [LICENSE](LICENSE). Upstream credits are in [NOTICE.md](NOTICE.md).
These skills are shared as they are, without support. Read a skill's `SKILL.md` and scripts
before you install it, as you should with any skill.
