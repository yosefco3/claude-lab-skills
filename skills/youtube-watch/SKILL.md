---
name: youtube-watch
description: >-
  Watch, transcribe and summarize YouTube videos and local video files from
  the command line, in two modes: economy (free captions or local Whisper + still
  frames only at the moments that matter) and full (Gemini watches the whole
  YouTube video). Use this whenever the user pastes a YouTube link (youtube.com/watch, youtu.be, /shorts, /live,
  /embed) or points at a video file on disk (.mp4, .mkv, .webm, .mov, a render)
  and wants a summary, the transcript, key points, quotes, a translation, what
  is shown on screen, or an answer to a question about the video ("תסכם את
  הסרטון", "תצפה ביוטיוב", "תצפה בסרטון הזה", "מה רואים בסרטון", "מה הוא אומר
  על...", "תוציא לי את הכתוביות", "תתמלל", "מצב חסכוני", "תראה את כל הסרטון";
  "summarize this video", "watch this video", "what does he say about...",
  "get the transcript", "economy mode", "watch the whole video").
  Default output: a very detailed summary in the user's language, technical
  terms and names kept in their original language.
---

# YouTube Watch

Four standard-library Python scripts in `scripts/` (`yt_subs.py` and `yt_watch.py` take YouTube only; `yt_local.py` and `yt_frames.py` also take a local file path) (run them with absolute
paths, `python3 ~/.claude/skills/youtube-watch/scripts/<name>.py`):

| Script | Does | Costs |
|---|---|---|
| `yt_subs.py URL --meta --every 30` | Downloads the video's own captions with yt-dlp (manual first, auto fallback), prints title/channel/duration and a clean transcript with `[mm:ss]` markers. Often only manual captions come through; auto-only videos exit 4 (see Errors). | nothing |
| `yt_local.py URL-or-FILE --every 30` | Transcribes locally with faster-whisper on the CPU (venv `~/.local/share/yt-whisper`, created on first use). For a URL it downloads the audio only (yt-dlp, never played); a local file is read as it is. Language: `--lang` if given, else the video's metadata (YouTube reports Hebrew as `iw`), else auto-detect. Model: `small.en` for English, the multilingual `small` for everything else (constants `EN_MODEL` / `MULTI_MODEL`; `--model` overrides). Its first stderr line says which language and model it used. Same `[mm:ss]` output as `yt_subs.py`. ~8 min of CPU per 30 min of English audio. The venv `~/.local/share/yt-whisper` needs about 1 GB of disk and `python3-venv`. Hebrew `small` output keeps the meaning but misspells names and places (עזה → "אזר") and can drop digits (1,200 → "12"): never quote it or state its numbers as fact; check numbers against frames, or rerun with `--model medium` when exact wording matters. The fallback when captions are blocked and Gemini is unavailable, and the only transcript route for a local file. | nothing (CPU time) |
| `yt_frames.py URL-or-FILE -t 65,3:10,12:00 --sheet` | Grabs one still frame per timestamp and tiles them into one labeled contact sheet JPEG (kept ≤ 1998 px each side, columns chosen for portrait or landscape). YouTube: straight from the stream, no full download. Local file: `--auto N` instead of (or on top of) `-t` picks up to N moments itself: ffmpeg scene cuts, uniform sampling when there are fewer than 8 cuts, near-duplicate frames dropped; `-t` times stay pinned. `--auto` is refused for YouTube because it decodes the whole video. | nothing |
| `yt_watch.py URL [-p "question"] [--start S --end S] [--transcript]` | Sends the URL to Gemini (a Gemini Flash model; set `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` to current ids), which watches speech **and** screen and answers. Default prompt = detailed summary; `--lang` (env `YT_SUMMARY_LANG`, default English) sets its language. | Gemini tokens + 1–4 min wait, billed to your Gemini API project. Key in `~/.config/youtube/gemini.env` (a line `GEMINI_API_KEY=...`) or the `GEMINI_API_KEY` env var. |

## Silence rule: the scripts are the only way to touch the video

The four scripts never play audio (`yt_local.py` downloads the audio track to a temp file and deletes it). The YouTube page does: the built-in
browser pane and Claude in Chrome autoplay the watch page through the user's
speakers, and the first seconds play before any mute script can run. So,
whatever fails:

- Never `navigate` to youtube.com / youtu.be / youtube-nocookie.com (watch,
  shorts, live, embed) in any browser tool: not to read the transcript panel,
  not to screenshot or zoom the player at a timestamp, not to "just check".
  Description and chapters come from `yt-dlp --skip-download --print`, never
  from the page.
- Never add `--extractor-args`, `--impersonate`, `--cookies` or
  `--cookies-from-browser` to a yt-dlp call, and never loop over
  `player_client` values: these work around
  the site's bot checks, which is not allowed here.
- Silent fallbacks instead, in this order:
  - captions blocked (`yt_subs.py` exit 4, HTTP 429): tell the user in one
    line, then `yt_local.py URL --every 30` (free, local, a few minutes of CPU;
    run it in the background) for the words. Use `yt_watch.py URL --transcript`
    (Gemini, costs credits) only when the user asked for Gemini or the local
    route fails; go to full mode only when the screen itself is the content.
  - a frame times out (`yt_frames.py` warning "timed out" / "Connection timed
    out"): rerun those timestamps once; still failing, add `--height 360`;
    still failing, `yt_watch.py URL --start S --end S+30 -p "what is shown here?"`.
- The one exception is the user asking explicitly to open the video in the
  browser. Then open only the embed page, which does not autoplay and stays
  muted when played: `https://www.youtube.com/embed/ID?start=S&mute=1`
  (add `&autoplay=1` only if they want it playing; it plays muted). Never
  the watch page.

## Modes

**Economy (default, `מצב חסכוני`)** — nothing is sent to Gemini unless you
choose to.

1. `yt_subs.py URL --meta --every 30` → read the transcript.
2. Pick the moments where the picture carries information the words don't:
   "as you can see here", "this slide", "look at this chart", code typed in a
   demo, a product shown, a diagram, before/after, the final result. Usually
   4–10 timestamps; prefer the middle of the segment, not its first second.
   If the words carry everything (a talk, an interview), zero frames is fine.
3. `yt_frames.py URL -t <list> --sheet` (silent, never the browser) → open the
   sheet with the Read tool
   (one image, every frame labeled with its time). Open a single frame at
   full size only when the sheet is too small to read (code, small text).
4. If one moment still needs motion or speech alignment, send **just that
   clip**: `yt_watch.py URL --start 180 --end 240 -p "what is shown here?"`.
5. Write the summary from the transcript, adding what the frames showed, each
   with its timestamp.

**Full (`מצב מלא`, "תראה את כל הסרטון")** — use when the user asks for it,
when the video has no captions (`yt_subs.py` exit 3), when visuals are the
content (screen demos, tutorials, unboxings, whiteboard math), or when the
economy pass left real questions. Run `yt_watch.py URL` once (no `-p`) for the
summary, or with `-p` for a specific question. For videos over ~1 hour expect
truncation: split with `--start/--end`. Still pull `yt_subs.py` when the user
wants exact quotes.

**Local file (a path on disk, e.g. `/path/to/video.mp4`)** —
always economy, since `yt_watch.py` takes YouTube only and nothing here
uploads a local file to Gemini.

1. `yt_local.py FILE --every 30` for the words (run it in the background;
   check its `language: … · model: …` line). A file with no audio track exits
   2 with "has no audio track": go straight to frames.
2. `yt_frames.py FILE --auto 12 --sheet` → open the sheet with Read. Add
   `-t` for moments the transcript flags ("look here", a number on screen):
   those stay pinned. Raise `--auto` for a long or busy video, not past ~24
   (one sheet stays readable).
3. Write the answer from the transcript and the sheet, as for YouTube. If the
   visuals still leave questions, say what is missing; do not upload the file
   anywhere.

Tell the user which mode you used, in one short line.

## Errors

- `yt_watch.py` exit 2 → key file empty: tell the user to paste the key into
  `~/.config/youtube/gemini.env` (`GEMINI_API_KEY=...`); stay in economy mode.
- Gemini 400 "not supported" / "could not fetch" → private, age-restricted,
  live, or too long. Use economy mode.
- 402 → credits depleted: check the billing of your Gemini API project, or use economy mode.
- 429 / 503 persist after the script's own retries and fallback → quota or
  load; say so, use economy mode, offer to retry later.
- `yt_subs.py` exit 3 → no captions; only full mode can help. If that also
  fails, say so plainly and never invent content from the title.
- `yt_subs.py` exit 4 → captions blocked (HTTP 429). Its stderr names the
  cause: automatic (ASR) captions need a PO token that this yt-dlp does not
  have, so videos with auto captions only (most of them) end here, while
  manual captions download fine; or the impersonation backend `curl_cffi`
  went missing (a Python upgrade can drop it; install curl_cffi next to
  yt-dlp, for example `pipx inject yt-dlp curl_cffi`).
  Tell the user in one line, do not add yt-dlp flags or plugins to get
  around it, and use the silent fallbacks above, never the browser.
- `yt_local.py` exit 2 → the audio download failed (same yt-dlp limits as
  above; no extra flags), the local file was not found, or it has no audio
  track. A transcript that reads as nonsense → the language was wrong: rerun
  with `--lang he` (or the right code), and if it is still poor, `--model
  medium` (slower; downloads a bigger model on first use, tell the user first).
  Exit 3 → faster-whisper failed: rebuild the venv
  (delete the venv directory `~/.local/share/yt-whisper` (ask the user first) and rerun; it needs `av<16`, and it runs on the CPU).
- `yt_watch.py` HTTP 403 "billing account has an outstanding balance" → the
  billing account is in debt: check the billing of your Gemini API project, or use economy mode (`yt_local.py`).
- `yt_frames.py` warning for a timestamp → beyond the end (drop it) or a
  stream timeout (retry per the silence rule). Never screenshot the player.

## Writing the answer

Defaults unless the user asks otherwise:

- **The user's language**, very detailed, in the order of the video, preserving names,
  numbers, dates, steps, examples and recommendations. Technical terms,
  product names and proper names stay in their original language.
- Open with one line: title + speaker/channel + duration. Close with the
  speaker's main conclusion, then `Source: [title](https://www.youtube.com/watch?v=ID)`.
- Visual observations carry their timestamp, e.g. `[03:10] on screen: ...`.
- For right-to-left languages, isolate left-to-right tokens (names, numbers, URLs) so the text renders correctly.
- Fidelity: say what the video said and showed. Mark anything inferred, and
  mention garbled captions or a truncated Gemini answer. Gemini's output is raw
  material: check it against the captions when they exist and write the reply
  in your own words.
