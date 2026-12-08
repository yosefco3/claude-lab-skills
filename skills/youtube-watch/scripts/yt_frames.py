#!/usr/bin/env python3
"""Grab still frames from a YouTube video or a local video file, optionally as a contact sheet.

YouTube source: resolves one direct stream URL with yt-dlp (never downloads the
video), then fast-seeks with ffmpeg (-ss before -i) for each timestamp.
Local file: ffmpeg reads the file directly. With --auto N (local only) the script
picks up to N moments itself: scene cuts (or uniform sampling when there are few
cuts), then drops near-duplicate frames and thins evenly to N.
--sheet builds a labeled contact sheet sized to stay within 1998 px per side
(Claude's Read limit), with a near-square layout for portrait videos.
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import math
import subprocess
import sys

_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)
FONT = next((p for p in _FONT_CANDIDATES if os.path.exists(p)), _FONT_CANDIDATES[0])
ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
SCENE_THRESHOLD = 0.20
SCENE_MIN = 8
DEDUP_THRESHOLD = 2.0
SHEET_MAX = 1998
VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".flv", ".wmv",
              ".mpg", ".mpeg", ".ts", ".3gp")


def parse_id(url):
    url = url.strip()
    if ID_RE.match(url):
        return url
    pats = [
        r"[?&]v=([A-Za-z0-9_-]{11})",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
        r"/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})",
    ]
    for p in pats:
        m = re.search(p, url)
        if m:
            return m.group(1)
    sys.exit(f"error: cannot parse a YouTube video id from {url!r}")


def parse_time(s):
    s = s.strip()
    try:
        if ":" in s:
            parts = s.split(":")
            if len(parts) > 3:
                raise ValueError
            secs = 0.0
            for p in parts:
                secs = secs * 60 + float(p)
        else:
            secs = float(s)
        if secs < 0:
            raise ValueError
        return secs
    except ValueError:
        sys.exit(f"error: bad timestamp {s!r} (use 65, 65.5, 1:05 or 1:02:30)")


def hms(secs):
    t = int(secs)
    return t // 3600, (t % 3600) // 60, t % 60


def label_of(secs):
    h, m, s = hms(secs)
    return f"{h}-{m:02d}-{s:02d}"


def clock_of(secs):
    h, m, s = hms(secs)
    return f"{h:02d}:{m:02d}:{s:02d}"


def get_stream_url(vid, height):
    fmt = (f"bv*[height<={height}][ext=mp4]/bv*[height<={height}]/"
           f"b[height<={height}]/b")
    cmd = ["yt-dlp", "-g", "-f", fmt, f"https://www.youtube.com/watch?v={vid}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        sys.exit("error: yt-dlp timed out after 60s")
    lines = r.stdout.strip().splitlines()
    if r.returncode != 0 or not lines:
        tail = "\n".join(r.stderr.strip().splitlines()[-5:])
        print(tail, file=sys.stderr)
        sys.exit(1)
    return lines[0]


def grab(stream, secs, path, q):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{secs:g}",
           "-i", stream, "-frames:v", "1", "-q:v", str(q), "-y", path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "ffmpeg timed out after 60s"
    if r.returncode != 0 or not os.path.exists(path) or os.path.getsize(path) == 0:
        if os.path.exists(path) and os.path.getsize(path) == 0:
            os.remove(path)
        err = r.stderr.strip().splitlines()
        return err[-1] if err else "no frame produced (timestamp beyond end?)"
    return None


def probe_duration(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", path], capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip().splitlines()[0])
    except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
        return None


def probe_size(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", path],
                           capture_output=True, text=True, timeout=60)
        w, h = r.stdout.strip().splitlines()[0].split("x")[:2]
        return int(w), int(h)
    except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
        return None


def scene_cuts(path):
    cmd = ["ffmpeg", "-hide_banner", "-i", path, "-vf",
           f"select='gt(scene,{SCENE_THRESHOLD:.2f})',showinfo", "-an", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        print("warning: scene detection timed out", file=sys.stderr)
        return []
    return [float(x) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr)]


def thumb(path):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", path, "-vf",
           "scale=16:16,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return None
    return r.stdout if r.returncode == 0 and len(r.stdout) == 256 else None


def thin(items, n):
    """Pick n items evenly, keeping first and last."""
    cnt = len(items)
    if n >= cnt:
        return list(items)
    if n <= 0:
        return []
    if n == 1:
        return [items[0]]
    return [items[round(i * (cnt - 1) / (n - 1))] for i in range(n)]


def auto_pick(path, duration, n, pinned):
    """Return (candidate times, n_cuts, engine)."""
    first = min(1.0, duration / 2)
    cuts = scene_cuts(path)
    if len(cuts) >= SCENE_MIN:
        engine = "scene"
        cand = [first] + [min(c + 0.5, max(duration - 0.1, 0)) for c in cuts]
    else:
        engine = "uniform"
        cand = [first] + [(i + 0.5) * duration / n for i in range(n)]
    cand = sorted({round(t, 3) for t in cand} - {round(p, 3) for p in pinned})
    # bound the work: grab at most 4*N candidates (evenly thinned, keeping first and last)
    cand = thin(cand, 4 * n)
    return cand, len(cuts), engine


def dedup(ok, pinned):
    """ok: [(t, path)] in time order. Drop frames nearly identical to the last kept one."""
    kept, dropped, last = [], 0, None
    pin = {round(p, 3) for p in pinned}
    for t, p in ok:
        th = thumb(p)
        if th is None or last is None:
            kept.append((t, p))
            last = th if th is not None else last
            continue
        diff = sum(abs(x - y) for x, y in zip(th, last)) / 256.0
        if diff <= DEDUP_THRESHOLD and round(t, 3) not in pin:
            os.remove(p)
            dropped += 1
        else:
            kept.append((t, p))
            last = th
    return kept, dropped


def build_sheet(frames, out, q, cols=3, width=640):
    """frames: list of (secs, path) in time order. Single ffmpeg call using xstack."""
    n = len(frames)
    font = f"fontfile={FONT}:" if os.path.exists(FONT) else ""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    chains = []
    for i, (secs, path) in enumerate(frames):
        cmd += ["-i", path]
        h, m, s = hms(secs)
        text = f"{h:02d}\\:{m:02d}\\:{s:02d}" if h else f"{m:02d}\\:{s:02d}"
        chains.append(
            f"[{i}:v]scale={width}:-2,drawtext={font}text='{text}':fontcolor=white:"
            f"fontsize=28:box=1:boxcolor=black@1:boxborderw=6:x=8:y=8[v{i}]")
    if n == 1:
        fc = chains[0].replace("[v0]", "[out]")
    else:
        c = max(1, min(cols, n))
        layout = []
        for i in range(n):
            col, row = i % c, i // c
            # y: sum of heights of the first cell of each previous row
            ys = [f"h{r * c}" for r in range(row)]
            y = "+".join(ys) if ys else "0"
            x = "+".join(f"w{j}" for j in range(i - col, i)) if col else "0"
            layout.append(f"{x}_{y}")
        ins = "".join(f"[v{i}]" for i in range(n))
        chains.append(f"{ins}xstack=inputs={n}:layout={'|'.join(layout)}:fill=black[out]")
        fc = ";".join(chains)
    cmd += ["-filter_complex", fc, "-map", "[out]", "-frames:v", "1",
            "-q:v", str(q), "-y", out]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not os.path.exists(out):
        err = r.stderr.strip().splitlines()[-3:]
        print("warning: contact sheet failed: " + " | ".join(err), file=sys.stderr)
        return False
    return True


def sheet_geometry(first_frame, n, cols_override):
    """Return (cols, cell_width) so the sheet is near-square and <= SHEET_MAX per side."""
    size = probe_size(first_frame) or (16, 9)
    w, h = size
    if cols_override:
        cols = max(1, min(cols_override, n))
    elif h > w:
        cols = min(n, 4 if n > 6 else 3)
    else:
        cols = min(n, 3)
    cw = min(640, SHEET_MAX // cols)
    rows = math.ceil(n / cols)
    # cell height is rounded up to even by scale=-2, so allow 2 px per row
    if rows * (cw * h / w + 2) > SHEET_MAX:
        cw = int((SHEET_MAX / rows - 2) * w / h)
    cw = max(16, cw - cw % 2)
    return cols, cw


def main():
    ap = argparse.ArgumentParser(
        description="Grab still frames from a YouTube video (stream, no download) or a "
                    "local video file, at given timestamps or auto-picked moments, "
                    "optionally as a labeled contact sheet.")
    ap.add_argument("src", help="YouTube URL / 11-char video id, or a local video file path")
    ap.add_argument("-t", "--times",
                    help="comma-separated timestamps: 65, 65.5, 1:05, 1:02:30 "
                         "(optional with --auto; then they are pinned and count against N)")
    ap.add_argument("--auto", type=int, metavar="N",
                    help="local files only: pick up to N moments automatically (scene cuts, "
                         "or uniform sampling when fewer than %d cuts), drop near-duplicate "
                         "frames, thin evenly to N" % SCENE_MIN)
    ap.add_argument("--height", type=int, default=480,
                    help="YouTube only: max video height used to pick the stream (default 480)")
    ap.add_argument("--outdir",
                    help="output dir (default /tmp/yt-frames/<id> or /tmp/yt-frames/local-<stem>)")
    ap.add_argument("--sheet", action="store_true",
                    help="also build a labeled contact sheet JPEG (<=1998 px per side; "
                         "3 columns landscape, 3-4 portrait)")
    ap.add_argument("--cols", type=int, help="contact sheet columns (overrides the automatic choice)")
    ap.add_argument("--quality", type=int, default=4,
                    help="JPEG quality for ffmpeg -q:v, 2=best 31=worst (default 4)")
    ap.add_argument("--json", action="store_true",
                    help="print a JSON array of {time_seconds, label, path}")
    a = ap.parse_args()

    path_src = os.path.expanduser(a.src.strip())
    local = os.path.isfile(path_src)
    if not local and (a.src.strip().startswith(("/", "~", "./", "../"))
                      or a.src.strip().lower().endswith(VIDEO_EXTS)):
        print(f"error: file not found: {a.src}", file=sys.stderr)
        sys.exit(1)
    if a.auto is not None and a.auto < 1:
        ap.error("--auto needs N >= 1")
    if a.auto is not None and not local:
        print("error: --auto needs a local file (it decodes the whole video)", file=sys.stderr)
        sys.exit(2)
    if not a.times and a.auto is None:
        ap.error("give -t/--times or --auto N")

    if local:
        stem = re.sub(r"[^A-Za-z0-9_-]", "_", os.path.splitext(os.path.basename(path_src))[0]) or "video"
        vid = stem
        outdir = a.outdir or f"/tmp/yt-frames/local-{stem}"
    else:
        vid = parse_id(a.src)
        outdir = a.outdir or f"/tmp/yt-frames/{vid}"

    times = sorted({parse_time(x) for x in (a.times or "").split(",") if x.strip()})
    if not times and a.auto is None:
        sys.exit("error: no timestamps given")

    duration = None
    if local:
        duration = probe_duration(path_src)
        if duration is None:
            print(f"error: cannot read duration of {a.src} (not a video?)", file=sys.stderr)
            sys.exit(1)
        keep = [t for t in times if t <= duration]
        for t in times:
            if t > duration:
                print(f"warning: {clock_of(t)} ({t:g}s) is beyond the end "
                      f"({duration:.1f}s), skipped", file=sys.stderr)
        times = keep
        if not times and a.auto is None:
            print("error: no timestamps within the video", file=sys.stderr)
            sys.exit(1)
    os.makedirs(outdir, exist_ok=True)

    stream = path_src if local else get_stream_url(vid, a.height)

    pinned = list(times)
    n_cuts, engine = 0, None
    cand = []
    if a.auto is not None:
        cand, n_cuts, engine = auto_pick(path_src, duration, a.auto, pinned)
    all_times = sorted(set(times) | set(cand))

    used = set()
    jobs = []
    for t in all_times:
        name = f"{vid}_{label_of(t)}"
        if name in used:
            name += f"_{int(round((t - int(t)) * 1000)):03d}"
        used.add(name)
        jobs.append((t, os.path.join(outdir, name + ".jpg")))
    ok = []
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [(t, p, ex.submit(grab, stream, t, p, a.quality)) for t, p in jobs]
        for t, p, f in futs:
            err = f.result()
            if err:
                print(f"warning: no frame at {clock_of(t)} ({t:g}s): {err}", file=sys.stderr)
            else:
                ok.append((t, p))
    if not ok:
        print("error: no frames could be extracted", file=sys.stderr)
        sys.exit(1)

    if a.auto is not None:
        ok, dropped = dedup(ok, pinned)
        pin = {round(p, 3) for p in pinned}
        pins = [x for x in ok if round(x[0], 3) in pin]
        rest = [x for x in ok if round(x[0], 3) not in pin]
        room = max(0, a.auto - len(pins))
        if len(rest) > room:
            chosen = thin(rest, room)
            for x in rest:
                if x not in chosen:
                    os.remove(x[1])
            rest = chosen
        ok = sorted(pins + rest)
        print(f"auto: {n_cuts} scene cuts, engine={engine}, {dropped} duplicates dropped, "
              f"{len(ok)} frames kept", file=sys.stderr)

    sheet = None
    if a.sheet:
        sp = os.path.join(outdir, f"{vid}_sheet.jpg")
        cols, cw = sheet_geometry(ok[0][1], len(ok), a.cols)
        if build_sheet(ok, sp, a.quality, cols=cols, width=cw):
            sheet = sp

    if a.json:
        print(json.dumps([{"time_seconds": t, "label": clock_of(t), "path": p}
                          for t, p in ok], ensure_ascii=False, indent=2))
        if sheet:
            print(f"sheet: {sheet}", file=sys.stderr)
    else:
        for t, p in ok:
            print(f"{clock_of(t)}\t{p}")
        if sheet:
            print(f"sheet\t{sheet}")


if __name__ == "__main__":
    main()
