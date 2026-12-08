#!/usr/bin/env python3
"""Fetch a YouTube video's subtitles with yt-dlp and print a clean transcript.

Prefers manual subtitles over auto-generated ones, picks the first language
from --lang that is available, strips VTT markup and rolling auto-caption
duplicates, and inserts sparse [mm:ss] timestamps.

Exit codes: 0 ok, 1 error, 3 no captions, 4 captions blocked (HTTP 429).
Exit 2 means bad input (unparseable video id or empty --lang).
Exit 4 is immediate (no retry) for automatic captions, which YouTube serves
only with a PO token that this yt-dlp lacks; manual captions get one retry.
"""
import argparse
import glob
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time

TIMEOUT = 180
EXIT_BLOCKED = 4
ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
URL_ID_RES = [
    re.compile(r"[?&]v=([A-Za-z0-9_-]{11})"),
    re.compile(r"youtu\.be/([A-Za-z0-9_-]{11})"),
    re.compile(r"/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})"),
]
NO_SUBS_MSG = "לסרטון אין כתוביות (לא ידניות ולא אוטומטיות)"


def parse_video_id(s):
    s = s.strip()
    if ID_RE.match(s):
        return s
    for rx in URL_ID_RES:
        m = rx.search(s)
        if m:
            return m.group(1)
    return None


def run_ytdlp(args):
    try:
        return subprocess.run(["yt-dlp"] + args, capture_output=True, text=True,
                              timeout=TIMEOUT)
    except FileNotFoundError:
        sys.exit("yt-dlp not found on PATH")
    except subprocess.TimeoutExpired:
        print(f"yt-dlp timed out after {TIMEOUT}s", file=sys.stderr)
        sys.exit(1)


def fail_ytdlp(res):
    lines = [l for l in res.stderr.splitlines() if l.strip()]
    print("\n".join(lines[-5:]), file=sys.stderr)
    sys.exit(1)


def exit_blocked(reason):
    """Print the diagnosis for `reason` and exit with EXIT_BLOCKED.

    reason: "no_backend" (no impersonation backend), "asr" (automatic captions
    need a PO token), or "rate" (rate limit persisted after one retry).
    """
    print("captions blocked: YouTube answered HTTP 429 to the caption download "
          f"(exit {EXIT_BLOCKED}).", file=sys.stderr)
    if reason == "no_backend":
        print("yt-dlp has no impersonation backend (curl_cffi missing), so YouTube "
              "refuses caption downloads from it; see "
              "https://github.com/yt-dlp/yt-dlp#impersonation", file=sys.stderr)
    elif reason == "asr":
        print("only automatic (ASR) captions exist for the requested languages; "
              "YouTube requires a PO token for those and this yt-dlp has no PO "
              "token provider (manual captions still work).", file=sys.stderr)
    elif reason == "rate":
        print("rate limit persisted after one retry.", file=sys.stderr)
    print("silent fallback: yt_watch.py URL --transcript   (Gemini, costs credits)",
          file=sys.stderr)
    print("never open the video in a browser: the page autoplays with sound.",
          file=sys.stderr)
    sys.exit(EXIT_BLOCKED)


def handle_429(res, args, kind, retried=False):
    """Handle a failed caption download (res.returncode != 0).

    `kind` is "manual" or "auto", the pass that failed. Returns a successful
    result (after one retry, manual pass only) or exits: EXIT_BLOCKED for
    HTTP 429, via fail_ytdlp for any other failure. A 429 with no
    impersonation backend, or on the auto pass (ASR captions need a PO token,
    which this yt-dlp lacks), is structural and is never retried.
    """
    if "HTTP Error 429" not in res.stderr:
        fail_ytdlp(res)
    if "no impersonate target is available" in res.stderr:
        exit_blocked("no_backend")  # structural block: retrying cannot help
    if kind == "auto":
        exit_blocked("asr")  # structural block: no PO token provider
    if retried:
        exit_blocked("rate")
    print("429 from YouTube, waiting 60 s and retrying once", file=sys.stderr)
    time.sleep(60)
    res = run_ytdlp(args)
    if res.returncode == 0:
        return res
    return handle_429(res, args, kind, retried=True)


def lang_of(path, vid):
    return os.path.basename(path)[len(vid) + 1:-len(".vtt")]


def pick_vtt(files, vid, langs):
    """Return (lang_tag, path) for the earliest language in `langs`."""
    by_lang = {lang_of(f, vid): f for f in files}
    for want in langs:
        if want in by_lang:
            return want, by_lang[want]
        for tag in sorted(by_lang):  # e.g. en-US / en-orig for "en"
            if tag.split("-")[0] == want:
                return tag, by_lang[tag]
    tag = sorted(by_lang)[0]
    return tag, by_lang[tag]


TS_RE = re.compile(
    r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})\s+-->\s+((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})")
TAG_RE = re.compile(r"<[^>]*>")


def to_secs(ts):
    parts = ts.replace(",", ".").split(":")
    secs = float(parts[-1]) + 60 * int(parts[-2])
    if len(parts) == 3:
        secs += 3600 * int(parts[0])
    return secs


def parse_vtt(text):
    """Return list of (start_sec, end_sec, [lines]) per cue."""
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = block.strip("\n").split("\n")
        if not lines or not lines[0].strip():
            continue
        if lines[0].startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        idx = next((i for i, l in enumerate(lines) if TS_RE.search(l)), None)
        if idx is None:
            continue
        m = TS_RE.search(lines[idx])
        out = []
        for l in lines[idx + 1:]:
            l = html.unescape(TAG_RE.sub("", l)).replace("\xa0", " ")
            l = re.sub(r"\s+", " ", l).strip()
            if l:
                out.append(l)
        if out:
            cues.append((to_secs(m.group(1)), to_secs(m.group(2)), out))
    return cues


def fmt_ts(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"[{h}:{m:02d}:{s:02d}]" if h else f"[{m:02d}:{s:02d}]"


def build_transcript(cues, every):
    # Collapse rolling duplicates: skip lines already shown in the previous cue.
    items = []  # (start, end, line)
    prev = set()
    for start, end, lines in cues:
        for l in lines:
            if l in prev:
                continue
            if items and items[-1][2] == l:
                continue
            items.append((start, end, l))
        prev = set(lines)

    paras = []
    cur = []
    last_marker = None
    last_end = None
    for start, end, line in items:
        marker = every > 0 and (last_marker is None or start - last_marker >= every)
        gap = last_end is not None and start - last_end > 3
        if cur and (marker or gap):
            paras.append(" ".join(cur))
            cur = []
        if marker:
            cur.append(fmt_ts(start))
            last_marker = start
        cur.append(line)
        last_end = end
    if cur:
        paras.append(" ".join(cur))
    return "\n".join(paras)


def fetch_subs(vid, url, langs, outdir):
    """Return (lang, path, kind) or None if there are no subtitles."""
    for old in glob.glob(os.path.join(outdir, vid + ".*.vtt")):
        os.remove(old)
    base = ["--skip-download", "--sub-format", "vtt", "--sub-lang", ",".join(langs),
            "--no-playlist", "-o", os.path.join(outdir, "%(id)s.%(ext)s"), url]
    for kind, flag in (("manual", "--write-sub"), ("auto", "--write-auto-sub")):
        args = [flag] + base
        res = run_ytdlp(args)
        if res.returncode != 0:
            res = handle_429(res, args, kind)
        files = glob.glob(os.path.join(outdir, vid + ".*.vtt"))
        if files:
            lang, path = pick_vtt(files, vid, langs)
            return lang, path, kind
    return None


def print_meta(url):
    res = run_ytdlp(["--dump-single-json", "--skip-download", "--no-playlist", url])
    if res.returncode != 0:
        fail_ytdlp(res)
    info = json.loads(res.stdout)
    d = info.get("upload_date") or ""
    if re.fullmatch(r"\d{8}", d):
        d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    dur = info.get("duration")
    if dur is None:
        dur_s = ""
    else:
        h, rem = divmod(int(dur), 3600)
        m, s = divmod(rem, 60)
        dur_s = f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
    print(f"Title: {info.get('title', '')}")
    print(f"Channel: {info.get('channel') or info.get('uploader') or ''}")
    print(f"Duration: {dur_s}")
    print(f"Upload date: {d}")
    print()


def main():
    ap = argparse.ArgumentParser(
        description="Print a clean plain-text transcript of a YouTube video "
                    "from its subtitles (manual preferred, else auto-generated).",
        epilog="Exit codes: 0 ok, 1 error, 3 no captions, "
               "4 captions blocked (HTTP 429); 2 bad input.")
    ap.add_argument("url", help="YouTube URL or 11-char video id")
    ap.add_argument("--lang", default="he,en",
                    help="comma list of languages, in priority order (default: he,en)")
    ap.add_argument("--every", type=int, default=60, metavar="N",
                    help="seconds between [mm:ss] markers; 0 = none (default: 60)")
    ap.add_argument("--outdir", help="directory for vtt files (default: /tmp/yt-subs/<id>)")
    ap.add_argument("--keep", action="store_true", help="keep the downloaded vtt files")
    ap.add_argument("--meta", action="store_true",
                    help="also print title, channel, duration, upload date first")
    a = ap.parse_args()

    vid = parse_video_id(a.url)
    if not vid:
        print(f"Cannot find a YouTube video id in: {a.url}", file=sys.stderr)
        return 2
    url = f"https://www.youtube.com/watch?v={vid}"
    langs = [l.strip() for l in a.lang.split(",") if l.strip()]
    if not langs:
        print("--lang is empty", file=sys.stderr)
        return 2
    default_dir = a.outdir is None
    outdir = a.outdir or os.path.join("/tmp/yt-subs", vid)
    os.makedirs(outdir, exist_ok=True)

    if a.meta:
        print_meta(url)

    try:
        found = fetch_subs(vid, url, langs, outdir)
        if not found:
            print(NO_SUBS_MSG, file=sys.stderr)
            return 3
        lang, path, kind = found
        with open(path, encoding="utf-8", errors="replace") as f:
            transcript = build_transcript(parse_vtt(f.read()), a.every)
        print(f"Subtitles: {lang} ({kind})", file=sys.stderr)
        print(transcript)
    finally:
        if not a.keep:
            for f in glob.glob(os.path.join(outdir, vid + ".*.vtt")):
                os.remove(f)
            if default_dir:
                try:
                    os.rmdir(outdir)
                except OSError:
                    pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
