#!/usr/bin/env python3
"""Watch a YouTube video with the Gemini API (YouTube URL passed directly)."""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
KEY_FILE = os.path.expanduser("~/.config/youtube/gemini.env")
KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

DEFAULT_PROMPT = (
    "Watch the whole video and write a very detailed summary of what is said "
    "and shown, in the order of the video. Open with a line giving the video's "
    "title and the speaker/channel. Keep every concrete detail: names, numbers, "
    "dates, steps, examples, recommendations and conclusions. Technical terms, "
    "product names and proper names stay in their original language. Do not "
    "invent anything that was not said; if a part is unclear, say so. End with "
    "a line titled 'Main conclusion'."
)
TRANSCRIPT_PROMPT = (
    "Provide a full verbatim transcript of this video, in the video's own "
    "language (do not translate). Put a [mm:ss] timestamp at the start of "
    "the transcript and roughly every 30 seconds thereafter. Do not "
    "summarize or omit anything."
)
# Appended to the summary and -p prompts (not to --transcript). Idea taken from
# Idea from bradautomates/claude-video (MIT), gemini.py PROMPT_SUFFIX.
EVIDENCE_SUFFIX = (
    "\n\nGive a [mm:ss] (or [h:mm:ss]) timestamp for every claim about a "
    "specific moment in the video. Separate what is shown on screen from what "
    "is said, when it matters. If the video neither shows nor says something "
    "the answer needs, state that explicitly instead of guessing."
)


def parse_video_id(s):
    s = s.strip()
    if ID_RE.match(s):
        return s
    m = re.match(
        r"^(?:https?://)?(?:(?:www|m|music)\.)?"
        r"(?:youtube\.com|youtube-nocookie\.com|youtu\.be)/(.*)$", s)
    if m:
        rest = m.group(1)
        if re.match(r"^(?:https?://)?(?:www\.)?youtu\.be/", s):
            cand = re.split(r"[?#/]", rest)[0]
        else:
            mv = re.match(r"watch\?(?:.*&)?v=([A-Za-z0-9_-]{11})", rest)
            if mv:
                return mv.group(1)
            mp = re.match(r"(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})", rest)
            cand = mp.group(1) if mp else ""
        if ID_RE.match(cand):
            return cand
    return None


def find_key():
    for name in KEY_NAMES:
        v = os.environ.get(name)
        if v and v.strip():
            return v.strip()
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            vals = {}
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, v = line.split("=", 1)
                v = v.strip().strip('"').strip("'").strip()
                vals[k.strip()] = v
        for name in KEY_NAMES:
            if vals.get(name):
                return vals[name]
    except OSError:
        pass
    return None


def http_error_message(e):
    try:
        body = e.read().decode("utf-8", "replace")
    except Exception:
        body = ""
    msg = body.strip()
    try:
        msg = json.loads(body)["error"]["message"]
    except Exception:
        pass
    return f"HTTP {e.code}: {msg}" if msg else f"HTTP {e.code} {e.reason}"


class ApiError(Exception):
    """API/network failure after retries. code is None for network errors."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


TRANSIENT_CODES = (429, 500, 502, 503, 504)
POST_WAITS = (10, 30, 60)
GET_WAITS = (10,)  # GET (--list-models): one retry, on 503 only


def request(url, key, body=None):
    headers = {"x-goog-api-key": key}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    is_post = body is not None
    waits = POST_WAITS if is_post else GET_WAITS
    attempt = 0
    while True:
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if is_post else "GET")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            code, msg, label = e.code, http_error_message(e), f"HTTP {e.code}"
            transient = code in TRANSIENT_CODES if is_post else code == 503
        except (urllib.error.URLError, OSError) as e:
            code, msg, label = None, f"Network error: {e}", "Network error"
            transient = is_post
        if transient and attempt < len(waits):
            wait = waits[attempt]
            attempt += 1
            print(f"{label}, retry {attempt}/{len(waits)} in {wait}s\u2026",
                  file=sys.stderr, flush=True)
            time.sleep(wait)
            continue
        raise ApiError(code, msg)


def should_fallback(e):
    if e.code in (429, 503):
        return True
    if e.code == 404:
        m = e.message.lower()
        return ("model" in m and ("not available" in m or "no longer available" in m
                                  or "not found" in m))
    return False


def main():
    ap = argparse.ArgumentParser(
        description="Watch a YouTube video with Gemini and print the answer.")
    ap.add_argument("url", nargs="?", help="YouTube URL or 11-char video id")
    ap.add_argument("-p", "--prompt", help="question/instruction (default: detailed summary)")
    ap.add_argument("--lang", default=os.environ.get("YT_SUMMARY_LANG") or "English",
                    help="language of the default summary (env YT_SUMMARY_LANG, default English)")
    ap.add_argument("--transcript", action="store_true",
                    help="ask for a verbatim transcript with [mm:ss] timestamps")
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL") or "gemini-3.8-flash",
                    help="model name (env GEMINI_MODEL, default gemini-3.8-flash)")
    ap.add_argument("--fallback-model",
                    default=os.environ.get("GEMINI_FALLBACK_MODEL") or "gemini-3.7-flash",
                    help="model to retry with if the primary is overloaded/unavailable "
                         "(env GEMINI_FALLBACK_MODEL, default gemini-3.7-flash)")
    ap.add_argument("--start", type=float, metavar="SECONDS", help="clip start offset")
    ap.add_argument("--end", type=float, metavar="SECONDS", help="clip end offset")
    ap.add_argument("--json", action="store_true", help="print raw API response JSON")
    ap.add_argument("--dry-run", action="store_true",
                    help="print request body and exit (no key/network)")
    ap.add_argument("--list-models", action="store_true",
                    help="list models and generateContent support")
    args = ap.parse_args()

    if args.list_models:
        key = find_key()
        if not key:
            return missing_key()
        try:
            data = request(f"{API_BASE}/models?pageSize=1000", key)
        except ApiError as e:
            print(e.message, file=sys.stderr)
            return 1
        for m in data.get("models", []):
            ok = "generateContent" in m.get("supportedGenerationMethods", [])
            print(f"{m.get('name', '?')}\t{'generateContent' if ok else '-'}")
        return 0

    if not args.url:
        ap.error("url is required")
    vid = parse_video_id(args.url)
    if not vid:
        print(f"Cannot parse a YouTube video id from: {args.url}", file=sys.stderr)
        return 2

    if args.prompt is not None:
        prompt = args.prompt + EVIDENCE_SUFFIX
    elif args.transcript:
        prompt = TRANSCRIPT_PROMPT
    else:
        prompt = DEFAULT_PROMPT + EVIDENCE_SUFFIX + f"\n\nWrite the answer in {args.lang}."

    def off(n):
        return f"{int(n)}s" if float(n).is_integer() else f"{n}s"

    fd = {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={vid}"}}
    vm = {}
    if args.start is not None:
        vm["start_offset"] = off(args.start)
    if args.end is not None:
        vm["end_offset"] = off(args.end)
    if vm:
        fd["video_metadata"] = vm
    body = {"contents": [{"parts": [fd, {"text": prompt}]}]}

    if args.dry_run:
        print(json.dumps(body, ensure_ascii=False, indent=2))
        return 0

    key = find_key()
    if not key:
        return missing_key()

    model = args.model
    try:
        data = request(f"{API_BASE}/models/{model}:generateContent", key, body)
    except ApiError as e:
        print(e.message, file=sys.stderr)
        if not should_fallback(e) or args.fallback_model == model:
            return 1
        model = args.fallback_model
        print(f"Falling back to {model}", file=sys.stderr, flush=True)
        try:
            data = request(f"{API_BASE}/models/{model}:generateContent", key, body)
        except ApiError as e2:
            print(e2.message, file=sys.stderr)
            return 1

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    reason = (data.get("promptFeedback") or {}).get("blockReason")
    cands = data.get("candidates") or []
    if reason or not cands:
        print(f"No answer: {reason or 'no candidates in response'}", file=sys.stderr)
        return 1
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    if not args.json:
        print(text)
    u = data.get("usageMetadata") or {}
    if "promptTokenCount" in u or "candidatesTokenCount" in u:
        print(f"model={model} tokens: prompt={u.get('promptTokenCount')} "
              f"candidates={u.get('candidatesTokenCount')}", file=sys.stderr)
    return 0


def missing_key():
    print(f"Missing Gemini API key: put GEMINI_API_KEY=... in {KEY_FILE} (or set it as an environment variable)",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
