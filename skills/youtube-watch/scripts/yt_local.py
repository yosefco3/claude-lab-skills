#!/usr/bin/env python3
"""Local, free transcript of a YouTube video (or a local video/audio file):
yt-dlp downloads the audio only (never plays it), faster-whisper transcribes it
on the CPU.

Use when yt_subs.py exits 4 (captions blocked) and yt_watch.py (Gemini) is not
available. First run creates the venv ~/.local/share/yt-whisper (faster-whisper,
av<16) and downloads the model on first use; later runs reuse both.
About 8 minutes of CPU per 30 minutes of audio.

Usage: yt_local.py URL_OR_FILE [--lang CODE] [--model NAME] [--every 30] [--keep DIR]

Input: a URL, or a path to a local file (mp4/mkv/webm/m4a/mp3/wav ...; no
download, a file without an audio track exits 2).

Language, in this order: --lang CODE if given ('' = auto-detect); else for a URL
the language yt-dlp reports in the video metadata (iw->he, en-US->en); else
(unknown, or a local file) auto-detect from the audio.
Model: --model if given; else language en -> EN_MODEL (small.en); any other
language or auto-detect -> MULTI_MODEL (small). Auto-detect runs on MULTI_MODEL
and switches to EN_MODEL when the detected language is en (unless --model given).

Prints one stderr line "language: he (from metadata) . model: small", then
"[mm:ss] text" lines ("[h:mm:ss]" from one hour); --every N adds a blank line
every N seconds.
Exit 2 = input or download failed, 3 = transcription failed.
"""
import argparse, os, shutil, subprocess, sys, tempfile

VENV = os.path.expanduser("~/.local/share/yt-whisper")
PY = os.path.join(VENV, "bin", "python")

EN_MODEL = "small.en"   # used for English
MULTI_MODEL = "small"   # used for every other language and for auto-detect

MEDIA_EXTS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".ts",
              ".m4a", ".mp3", ".wav", ".flac", ".ogg", ".opus", ".aac", ".wma")
LANG_FIX = {"iw": "he", "in": "id", "ji": "yi"}

WORKER = r'''
import sys
from faster_whisper import WhisperModel
audio, lang, lang_src, model_arg, en_model, multi_model = sys.argv[1:7]

def stamp(t):
    t = int(t)
    h, rem = divmod(t, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"

def load(name):
    return WhisperModel(name, device="cpu", compute_type="int8")

if lang:
    model_name = model_arg or (en_model if lang == "en" else multi_model)
    model = load(model_name)
    src = lang_src
else:
    model_name = model_arg or multi_model
    model = load(model_name)
    det, prob = None, None
    if hasattr(model, "detect_language"):
        try:
            from faster_whisper import decode_audio
            r = model.detect_language(decode_audio(audio, sampling_rate=16000))
            det, prob = r[0], r[1]
        except Exception as e:
            print("detect_language failed:", e, file=sys.stderr)
    if det is None:
        _, info0 = model.transcribe(audio, beam_size=1, language=None)
        det, prob = info0.language, info0.language_probability
    lang = det
    src = f"detected, p={prob:.2f}"
    if lang == "en" and not model_arg:
        model_name = en_model
        model = load(model_name)

print(f"language: {lang} ({src}) \u00b7 model: {model_name}", file=sys.stderr, flush=True)
segs, info = model.transcribe(audio, beam_size=3, vad_filter=True, language=lang)
print("duration", round(info.duration), file=sys.stderr)
for s in segs:
    print(f"{int(s.start)}\t[{stamp(s.start)}] {s.text.strip()}", flush=True)
'''


def normalize_lang(s):
    """Metadata/user language string -> bare ISO code, or None if unknown."""
    if s is None:
        return None
    s = s.strip().lower().replace("_", "-")
    if not s or s in ("na", "none", "null", "und"):
        return None
    s = s.split("-")[0]
    return LANG_FIX.get(s, s) or None


def pick_model(lang, model_arg):
    """Model name for a known language (None = auto-detect) and --model value."""
    if model_arg:
        return model_arg
    return EN_MODEL if lang == "en" else MULTI_MODEL


def is_url(src: str) -> bool:
    return "://" in src


def looks_like_path(src: str) -> bool:
    return (src.startswith(("/", "~", "./", "../")) or src.lower().endswith(MEDIA_EXTS)) \
        and not is_url(src)


def check_audio_track(path: str) -> None:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                            "-show_entries", "stream=index", "-of", "csv=p=0", path],
                           capture_output=True, text=True)
    except FileNotFoundError:
        print("warning: ffprobe not found, skipping the audio-track check", file=sys.stderr)
        return
    if not r.stdout.strip():
        print(f"error: {path} has no audio track", file=sys.stderr)
        sys.exit(2)


def metadata_lang(url: str):
    try:
        r = subprocess.run(["yt-dlp", "--skip-download", "--no-playlist",
                            "--print", "%(language)s", "--", url],
                           capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if r.returncode != 0:
        return None
    lines = r.stdout.strip().splitlines()
    return normalize_lang(lines[0]) if lines else None


def ensure_venv() -> None:
    if os.path.exists(PY):
        return
    print("creating venv", VENV, file=sys.stderr)
    subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
    subprocess.run([os.path.join(VENV, "bin", "pip"), "install", "-q",
                    "faster-whisper", "av>=11,<16"], check=True)


def download(url: str, out_dir: str) -> str:
    cmd = ["yt-dlp", "-f", "bestaudio[ext=m4a]/bestaudio", "--no-playlist",
           "-o", os.path.join(out_dir, "audio.%(ext)s"), "--", url]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr.strip()[-800:], file=sys.stderr)
        sys.exit(2)
    for name in os.listdir(out_dir):
        if name.startswith("audio."):
            return os.path.join(out_dir, name)
    print("no audio file after download", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", help="URL or path to a local video/audio file")
    ap.add_argument("--model", default=None,
                    help=f"faster-whisper model (default: {EN_MODEL} for English, {MULTI_MODEL} otherwise; medium, large-v3 ...)")
    ap.add_argument("--lang", default=None,
                    help="ISO language code; '' = auto-detect; default: from video metadata, else auto-detect")
    ap.add_argument("--every", type=int, default=0, help="blank line every N seconds")
    ap.add_argument("--keep", default=None, help="keep the audio in this directory")
    a = ap.parse_args()

    src = os.path.expanduser(a.src)
    local = os.path.isfile(src)
    if not local and looks_like_path(a.src):
        print(f"error: file not found: {a.src}", file=sys.stderr)
        sys.exit(2)
    if local:
        check_audio_track(src)

    if a.lang is not None:
        lang, lang_src = normalize_lang(a.lang), "given"
    elif local:
        lang, lang_src = None, ""
    else:
        lang, lang_src = metadata_lang(a.src), "from metadata"
    if lang is None:
        lang_src = ""

    ensure_venv()
    tmp = a.keep or tempfile.mkdtemp(prefix="yt_local_")
    os.makedirs(tmp, exist_ok=True)
    try:
        audio = src if local else download(a.src, tmp)
        worker = os.path.join(tmp, "worker.py")
        with open(worker, "w") as f:
            f.write(WORKER)
        proc = subprocess.Popen([PY, "-I", worker, audio, lang or "", lang_src,
                                 a.model or "", EN_MODEL, MULTI_MODEL],
                                stdout=subprocess.PIPE, text=True,
                                # The hf_xet downloader stalled at 0 bytes here;
                                # plain HTTP downloads models reliably.
                                env={**os.environ, "HF_HUB_DISABLE_XET": "1"})
        next_break = a.every
        for line in proc.stdout:
            start, _, text = line.rstrip("\n").partition("\t")
            if a.every and int(start) >= next_break:
                print()
                next_break = (int(start) // a.every + 1) * a.every
            print(text)
        if proc.wait() != 0:
            print("transcription failed", file=sys.stderr)
            sys.exit(3)
    finally:
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
