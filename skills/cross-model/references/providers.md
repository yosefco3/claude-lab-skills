# Profiles and providers

A profile is one model reachable through the Claude Code CLI: your own Claude login, a local Ollama model, or any cloud provider that serves an Anthropic-compatible `/v1/messages` endpoint. The runner is `~/.claude/skills/cross-model/scripts/xm`.

```bash
XM=~/.claude/skills/cross-model/scripts/xm
$XM list                  # every profile: model, endpoint host, family, default marker, key set/unset
$XM ping <profile>        # one tiny call (prompt "Reply with exactly the word OK.", no tools)
$XM run <profile> ...     # exec the CLI as that profile
$XM init <name> ...       # create a profile
```

## The `profiles` and `add <name>` commands

- **`profiles`:** run `$XM list`, then `$XM ping <name>` for each profile (ping is one tiny call; a local model's first ping also loads it into memory, so allow `XM_PING_TIMEOUT=240`). Report one line each: ok/failed, model, seconds, and the fix from "Troubleshooting" for failures.
- **`add <name>`:** ask the user for the base URL (or none), the model id and the family; get these from the provider's own docs, never from memory. Run `$XM init <name> --base-url ... --model ... --family ...`, print the path, and tell the user to paste the key after `ANTHROPIC_AUTH_TOKEN=` in that file themselves, then run `$XM ping <name>`. Never ask for the key in chat. If the user pastes one anyway, do not write it anywhere, tell them to put it in the file, and suggest rotating it.

## Profile file format

`~/.config/cross-model/profiles/<name>.env`, mode 600 (directory 700), plain shell `KEY=value` lines. The name is letters, digits, `.`, `_`, `-`.

| Variable | Required | Meaning |
|---|---|---|
| `XM_MODEL` | yes | Model id exactly as the endpoint names it. Passed as `--model`. |
| `ANTHROPIC_BASE_URL` | no | The endpoint. Absent = the user's own Claude login, no isolation. |
| `ANTHROPIC_AUTH_TOKEN` | no | The key for that endpoint. Written by the user, never by Claude, never on a command line. |
| `XM_FAMILY` | no | Model family (`claude`, `qwen`, ...). `claude` triggers the same-family notice in SKILL.md. |
| `XM_DEFAULT` | no | `1` marks the profile used when none is named. Keep it on one profile only. |
| `XM_NOTE` | no | One line shown by `xm list`. |

A profile with `ANTHROPIC_BASE_URL` runs isolated: `CLAUDE_CONFIG_DIR=~/.config/cross-model/state/<name>/` (so it never touches the real Claude login or its history), the user's own `ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` are removed from its environment so they can never reach a third-party endpoint, non-essential Anthropic traffic is disabled, and the CLI's internal haiku/sonnet/opus aliases point at `XM_MODEL`. A profile without a base URL leaves the environment untouched.

Create one with `xm init`, then edit the values:

```bash
$XM init <name> [--base-url URL] [--model ID] [--family F]
```

It writes the profile with an empty `ANTHROPIC_AUTH_TOKEN=` line and a comment saying where to paste the key, refuses to overwrite an existing profile, never accepts a key as an argument, and prints the path. Other settings (`XM_DEFAULT`, `XM_NOTE`) are edited in the file.

Environment knobs: `XM_PING_TIMEOUT` (seconds, default 180), `XM_CLI` (path of the CLI binary), `XM_HOME` (default `~/.config/cross-model`).

## Example A: Claude fallback (your own login)

No base URL, so it uses the logged-in Claude Code account.

```bash
# ~/.config/cross-model/profiles/claude.env
XM_MODEL=sonnet
XM_FAMILY=claude
XM_DEFAULT=1
XM_NOTE="your own Claude login: fresh-context review, same family"
```

Same-family caveat: a Claude model reviewing a Claude plan gives a fresh context and a different model size, not another family's blind spots. It is still useful when no other provider is reachable, but say so to the user (SKILL.md rule 4) and do not present it as a cross-family second opinion. It uses the user's Claude usage allowance. If `xm ping claude` says the OAuth session expired, the CLI binary has no valid login: the user signs in with the Claude CLI (`/login`) and retries.

## Example B: local Ollama

A recent Ollama serves an Anthropic-compatible `/v1/messages` on `http://localhost:11434`. Free and private: nothing leaves the machine.

```bash
# ~/.config/cross-model/profiles/local-qwen.env
XM_MODEL=qwen2.5-coder:7b
XM_FAMILY=qwen
XM_NOTE="experimental: local 7B"
ANTHROPIC_BASE_URL=http://localhost:11434
ANTHROPIC_AUTH_TOKEN=ollama      # Ollama ignores the key; any non-empty value works. Not a secret.
```

Caveats:
- A 7B model on a small GPU is slow (the first call also loads the model: about 50 s; later calls are fast) and weak at long agentic prompts. It is fine for a quick sanity review, not a substitute for a strong model, and it will rarely finish a multi-file build.
- Claude Code's system prompt is long, so the model needs a large context window. Ollama's default can be as small as 4096 tokens (that is what `ollama ps` showed); the prompt is then truncated and the model answers with garbage such as raw tool-call JSON instead of a review. Check with `ollama show <model>` (model maximum, 32768 for qwen2.5-coder:7b) and `ollama ps` (the CONTEXT actually loaded). Raise the server default with the `OLLAMA_CONTEXT_LENGTH` environment variable (for the systemd service: `sudo systemctl edit ollama`, add `Environment="OLLAMA_CONTEXT_LENGTH=16384"` under `[Service]`, then `sudo systemctl restart ollama`), or bake `PARAMETER num_ctx 16384` into a Modelfile. Check the Ollama docs for your version. A bigger context grows the KV cache; on 6 GB, 16k is the realistic ceiling before layers spill to the CPU and it gets slower.

**Example: a 32k-context variant**: a 32k variant made without touching the system service:

```bash
printf 'FROM qwen2.5-coder:7b\nPARAMETER num_ctx 32768\n' > Modelfile
ollama create qwen2.5-coder:7b-32k -f Modelfile
```

Measured: about 28 s for one short review round, loaded 39% CPU / 61% GPU (8.7 GB),
correct `VERDICT:` line and a session id for `--resume`. The critique is shallow: on a
test plan it caught "no tests" but missed "deploy to production on Friday evening".
Treat its review as a cheap extra pass, never as the only one. Remove it with `ollama rm qwen2.5-coder:7b-32k`.
- `ping` can pass at 4096 because its prompt has no tools; real review runs are where the truncation shows. Judge a local model by a real round, not by ping alone.

## Example C: a cloud provider with an Anthropic-compatible endpoint

Base URL, key and model id all come from the provider's own documentation; look up "Anthropic-compatible" or "Claude Code" in their docs. Do not guess them and do not rely on remembered URLs.

```bash
# ~/.config/cross-model/profiles/<provider>.env
XM_MODEL=<model id from the provider's docs>
XM_FAMILY=<family>
ANTHROPIC_BASE_URL=<endpoint from the provider's docs>
ANTHROPIC_AUTH_TOKEN=            # the user pastes the key here, in the file only
```

Create it with `xm init`, have the user paste the key, then `xm ping <provider>` before first use. For reference, Z.ai's endpoint was `https://api.z.ai/api/anthropic`.

A cloud profile receives every file the model reads and every prompt it is sent. Prompts name files rather than pasting them, and `.env` files and credentials are never included (SKILL.md).

## Other CLIs (Codex CLI, Gemini CLI): not supported yet

Neither is supported and `xm` only drives the Claude Code CLI. To add one, give `xm` an `XM_KIND=<cli>` profile variable (default `claude`) and a branch in `run` and `ping` that meets this contract:

1. **Non-interactive prompt:** takes a prompt from an argument or stdin, runs to completion, exits non-zero on failure, never waits for input.
2. **Read-only mode:** a mode or flag in which the model can read the repo but cannot write files, run shell commands or reach the network (review mode depends on it; if the CLI cannot guarantee this, it cannot be a reviewer).
3. **Write mode:** a mode in which it can edit files in the cwd without prompts (build mode, clean tree only).
4. **Machine-readable output:** JSON or JSONL with the final reply text, an error flag and a session id; the procedures extract `result`, `is_error` and `session_id` and need an adapter that maps to them.
5. **Resume the same session:** a way to continue a previous session by id so a later round remembers earlier critiques.

If any of the five is missing, the CLI is not a fit for that mode. `ping` must also work with the same tiny prompt and return ok/failed, the model, the seconds and the reply or error.

## Troubleshooting from the ping output

`xm ping` prints `ok` or `failed`, the model, the seconds, the reply or the error, and a `hint:` line for the common causes:

| Ping shows | Cause | Fix |
|---|---|---|
| `401`, `unauthorized`, `invalid api key` | Key missing or wrong | Check `ANTHROPIC_AUTH_TOKEN` in the profile file (`xm list` shows `key: unset` when empty). The user fixes it; Claude never touches the key. |
| `404`, `model not found`, "issue with the selected model" | Wrong model id | Check `XM_MODEL` against the provider's model list (`ollama list` for Ollama). |
| `cannot reach host` / `connection refused` (curl exit 7), DNS (6) | Endpoint down or wrong URL | Check `ANTHROPIC_BASE_URL`; for Ollama, `systemctl status ollama` or `ollama serve`. |
| `timeout after Ns` | Model too slow, or still loading | Retry once with a larger `XM_PING_TIMEOUT` (a local model's first call loads it); if it still times out, use a faster model. |
| `OAuth session expired` / not logged in (claude profile) | No valid Claude login for the CLI | Sign in with the Claude CLI (`/login`), then ping again. |

Warnings on stderr such as `[claude-code:unrecognized_model]` or gateway notices about auto mode are harmless; the procedures send stderr to a file for that reason, so never merge it into the JSON output (`2>&1`).

**Example: DeepSeek (check the provider's current docs for the endpoint and model ids).** Profile `deepseek`: `ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic`,
`XM_MODEL=deepseek-v4-pro` (or the cheaper `deepseek-flash`), per api-docs.deepseek.com. One short review
round took about 5 s and caught both planted problems. The cost Claude Code prints is its own estimate,
not DeepSeek's bill. Plans and any files the reviewer reads go to DeepSeek's servers.

**Per-profile CLI knobs:** a profile may set `XM_EXTRA_ENV="NAME=value ..."`; `xm run` exports
each entry, accepting only `CLAUDE_CODE_*` names and `MAX_THINKING_TOKENS` (never credentials).
Example, the `deepseek-flash` builder profile:
`XM_EXTRA_ENV="CLAUDE_CODE_EFFORT_LEVEL=low CLAUDE_CODE_MAX_OUTPUT_TOKENS=64000"`.
