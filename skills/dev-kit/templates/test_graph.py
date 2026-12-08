#!/usr/bin/env python3
"""
Test Graph — maps test files to source files, runs the suite, writes TEST_GRAPH.md.

Stack-agnostic: pick a PRESET and edit the CONFIG block below, then run:

    python3 scripts/test_graph.py              # run tests + write TEST_GRAPH.md
    python3 scripts/test_graph.py --junit XML  # take the numbers from a run that finished
    python3 scripts/test_graph.py --no-run     # write TEST_GRAPH.md without running tests
    python3 scripts/test_graph.py --json       # emit JSON to stdout instead

The time limit of the run is --timeout or TEST_GRAPH_TIMEOUT (seconds). A run that did
not finish exits non-zero and writes nothing. An interrupted run can leave a JUnit report
that looks whole, so give --junit only the report of a run that ran to its end
(step_done.sh stops before the graph when its run exits non-zero).

Outputs: TEST_GRAPH.md  +  scripts/test_history.json (last 50 runs, coverage trend).
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# ─────────────────────────── CONFIG (edit per project) ───────────────────────────
# Ready-made stack presets. Pick one in CONFIG["preset"]; any key set directly in
# CONFIG overrides the preset.
#   junit_args — added to test_cmd so the run writes a JUnit report ({path}), which the
#                numbers come from. [] → they are parsed from the run's text output. Set
#                [] when you replace test_cmd with a command that cannot take these flags
#                (e.g. jest, or "npm test", which does not pass them on).
PRESETS = {
    "pytest": {
        "test_cmd": ["python3", "-m", "pytest", "-v", "--tb=no", "--no-header",
                     "-p", "no:cacheprovider"],
        "junit_args": ["--junitxml={path}"],
        "source_exts": [".py"],
        "test_globs": ["test_*.py", "*_test.py"],
        "test_dirs": ["tests"],
    },
    "vitest": {
        "test_cmd": ["pnpm", "vitest", "run", "--reporter=verbose"],
        "junit_args": ["--reporter=junit", "--outputFile.junit={path}"],
        "source_exts": [".ts", ".tsx", ".js", ".jsx"],
        "test_globs": ["*.test.ts", "*.test.tsx", "*.test.js", "*.spec.ts"],
        "test_dirs": [],
    },
    "go": {
        "test_cmd": ["go", "test", "-v", "./..."],
        "junit_args": [],  # go test writes no JUnit report
        "source_exts": [".go"],
        "test_globs": ["*_test.go"],
        "test_dirs": [],
    },
}

CONFIG = {
    "preset": "pytest",
    # Directories scanned for SOURCE files (relative to repo_root).
    "source_dirs": ["app"],
    # Directories scanned for TEST files. Empty → same as source_dirs (colocated).
    # "test_dirs": ["tests"],
    # Mapping strategy — "auto" is right for almost everyone:
    #   "auto"      — colocated sibling first, then by name across source_dirs
    #   "colocated" — foo.test.ts → sibling foo.ts only
    #   "by_name"   — tests/test_foo.py → every foo.py under source_dirs
    #   "manual"    — MANUAL_MAP only
    # MANUAL_MAP entries are always merged on top, whatever the strategy.
    "mapping": "auto",
    # Paths (substring match) to treat as LOW / HIGH priority when uncovered.
    "low_priority": ["config", "constants", "__init__", "__main__", "index.", "main.",
                     "types", "schema"],
    "high_priority": ["service", "controller", "repositor", "route", "handler"],
    # Where the repo root is, in directory levels above this script (2 = scripts/ in
    # the repo root; 3 = private/scripts/ in a public/private split).
    "repo_root_depth": 2,
    # Where TEST_GRAPH.md is written, relative to the repo root ("." = root,
    # "private" = the private folder of a public/private split).
    "output_dir": ".",
}

# test_path -> [source_paths], relative to the repo root. Used by every strategy for
# tests the auto-mapper misses (integration tests, tests covering several modules).
MANUAL_MAP: dict[str, list[str]] = {
    # "tests/test_api.py": ["app/api.py", "app/auth.py"],
}
# ──────────────────────────────────────────────────────────────────────────────────

_preset = PRESETS[CONFIG.get("preset", "pytest")]
for _k, _v in _preset.items():
    CONFIG.setdefault(_k, _v)

REPO_ROOT = Path(__file__).resolve().parents[CONFIG.get("repo_root_depth", 2) - 1]
OUT_DIR = (REPO_ROOT / CONFIG.get("output_dir", ".")).resolve()
HISTORY_PATH = Path(__file__).resolve().parent / "test_history.json"
MAX_HISTORY = 50
# Seconds. A suite grows: keep this far above what a full run takes on a busy machine.
DEFAULT_TIMEOUT = 1800
SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build",
             ".next", "target", "vendor", "coverage"}
# Normalises a test file stem to its source stem:
#   test_foo → foo · foo_test → foo · foo.test / foo.spec → foo
_STEM_RE = re.compile(r"^test_|(_test|\.test|\.spec)$")


def is_test(path: Path) -> bool:
    return any(path.match(g) for g in CONFIG["test_globs"])


def _walk(dirs: list[str]):
    for d in dirs:
        base = REPO_ROOT / d
        if not base.exists():
            continue
        for ext in CONFIG["source_exts"]:
            for f in base.rglob(f"*{ext}"):
                if SKIP_DIRS.intersection(f.parts):
                    continue
                yield f


def find_test_files() -> list[Path]:
    dirs = CONFIG.get("test_dirs") or CONFIG["source_dirs"]
    return sorted({f for f in _walk(dirs) if is_test(f)})


def find_source_files() -> list[Path]:
    return sorted({f for f in _walk(CONFIG["source_dirs"]) if not is_test(f)})


def rel(p: Path) -> str:
    return str(p.relative_to(REPO_ROOT))


def source_stem(t: Path) -> str:
    stem = t.stem
    for _ in range(2):  # strip both a prefix and a suffix if present
        stem = _STEM_RE.sub("", stem)
    return stem


def build_map() -> dict[str, list[str]]:
    """source_rel -> [test_rel]."""
    mapping: dict[str, list[str]] = defaultdict(list)
    strategy = CONFIG["mapping"]

    if strategy != "manual":
        by_stem: dict[str, list[Path]] = defaultdict(list)
        for s in find_source_files():
            by_stem[s.stem].append(s)
        for t in find_test_files():
            stem = source_stem(t)
            hits: list[Path] = []
            if strategy in ("auto", "colocated"):
                hits = [t.with_name(stem + ext) for ext in CONFIG["source_exts"]
                        if t.with_name(stem + ext).exists()][:1]
            if not hits and strategy in ("auto", "by_name"):
                hits = by_stem.get(stem, [])
            for h in hits:
                mapping[rel(h)].append(rel(t))
            if not hits:
                mapping[f"(no source found for {t.name})"].append(rel(t))

    for test_path, sources in MANUAL_MAP.items():
        for s in sources:
            if test_path not in mapping[s]:
                mapping[s].append(test_path)
        # a manually mapped test is no longer "unmapped"
        mapping.pop(f"(no source found for {Path(test_path).name})", None)
    return dict(mapping)


def priority(src: str) -> tuple[str, str]:
    for pat in CONFIG["high_priority"]:
        if pat in src:
            return "HIGH", "🔴"
    for pat in CONFIG["low_priority"]:
        if pat in src:
            return "LOW", "⚪"
    return "MEDIUM", "🟡"


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
# In the text of a failed run: some tests are in no count.
_INCOMPLETE_RE = re.compile(
    r"^FAIL\s.*\[(?:build|setup) failed\]"  # go: a package that did not build
    r"|^(?:panic|fatal error): "            # go: the package's later tests never ran
    r"|Failed Suites \d+"                   # vitest: a file or describe block failed
    r"|Test suite failed to run",           # jest
    re.M)


def parse_results(out: str) -> tuple[int, int]:
    """(passed, failed) from the text of a run that wrote no JUnit report."""
    out = _ANSI_RE.sub("", out)
    # go test -v:  "--- PASS: TestX (0.00s)" / "--- FAIL: TestY (0.00s)"
    go_pass = len(re.findall(r"^\s*--- PASS:", out, re.M))
    go_fail = len(re.findall(r"^\s*--- FAIL:", out, re.M))
    if go_pass or go_fail:
        return go_pass, go_fail
    # Both numbers come from one summary line; either may be missing or come first.
    #   vitest "Tests  1 failed | 12 passed (13)"  ·  jest "Tests:  1 failed, 12 passed, …"
    #   other  "1 failed, 12 passed in 0.3s"
    # "Test Files" and "Test Suites" count files, not tests.
    lines = [line for line in out.splitlines()
             if re.search(r"\d+\s+(passed|failed)\b", line)
             and not re.match(r"\s*Test (Files|Suites)\b", line)]
    if not lines:
        return 0, 0
    tests = [line for line in lines if re.match(r"\s*Tests\b", line)]
    summary = (tests or lines)[-1]

    def count(word: str) -> int:
        m = re.search(rf"(\d+)\s+{word}\b", summary)
        return int(m.group(1)) if m else 0

    return count("passed"), count("failed")


class RunDidNotFinish(Exception):
    """There is no complete result, so there are no numbers to write."""


def _counted(passed: int, failed: int) -> tuple[int, int]:
    if passed + failed == 0:
        raise RunDidNotFinish("the run reports no passed or failed test")
    return passed, failed


def _unloaded_file(root: ET.Element) -> str | None:
    """The report's mark for a test file that did not load: its tests are in no count."""
    for suite in root.iter("testsuite"):
        for case in suite.findall("testcase"):
            marks = case.findall("error") + case.findall("failure")
            # pytest says so in the message
            if any(m.get("message") == "collection failure" for m in marks):
                return case.get("name") or "?"
            # vitest reports the whole file as one failed case that carries its name
            if marks and case.get("name") == case.get("classname") == suite.get("name"):
                return case.get("name")
    return None


def read_junit(path: Path) -> tuple[int, int]:
    """(passed, failed) from a JUnit XML report. An error counts as a failure."""
    totals = dict.fromkeys(("tests", "failures", "errors", "skipped"), 0)
    try:
        root = ET.parse(path).getroot()
        for suite in root.iter("testsuite"):
            for key in totals:
                totals[key] += int(suite.get(key, 0))
    except (OSError, ET.ParseError, ValueError) as e:
        raise RunDidNotFinish(f"cannot read the JUnit report {path}: {e}") from e
    unloaded = _unloaded_file(root)
    if unloaded:
        raise RunDidNotFinish(
            f"the JUnit report {path} has a collection failure (a test file that did not "
            f"load): {unloaded}")
    failed = totals["failures"] + totals["errors"]
    return _counted(totals["tests"] - failed - totals["skipped"], failed)


def run_tests(timeout: float) -> tuple[int, int]:
    """Run the suite and return (passed, failed)."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "junit.xml"
        junit_args = [a.replace("{path}", str(report)) for a in CONFIG["junit_args"]]
        try:
            proc = subprocess.run(
                CONFIG["test_cmd"] + junit_args, capture_output=True, text=True,
                cwd=str(REPO_ROOT), timeout=timeout,
            )
        except subprocess.TimeoutExpired as e:
            raise RunDidNotFinish(
                f"the suite did not finish within {timeout:g} s "
                "(raise the limit with --timeout or TEST_GRAPH_TIMEOUT)") from e
        except OSError as e:
            raise RunDidNotFinish(f"could not run the suite: {e}") from e
        out = proc.stdout + proc.stderr
        tail = "\n".join(out.splitlines()[-15:])
        # 0: all passed, 1: some failed. Anything else is a broken or interrupted run.
        if proc.returncode not in (0, 1):
            raise RunDidNotFinish(
                f"the test command exited with {proc.returncode}\n{tail}")
        try:
            if junit_args:
                passed, failed = read_junit(report)
            else:
                mark = proc.returncode and _INCOMPLETE_RE.search(_ANSI_RE.sub("", out))
                if mark:
                    raise RunDidNotFinish(
                        f"part of the suite did not run: {mark.group().strip()!r}")
                passed, failed = _counted(*parse_results(out))
        except RunDidNotFinish as e:
            raise RunDidNotFinish(f"{e}\n{tail}") from e
        # e.g. an error outside any test: the command fails, every counted test passes
        if proc.returncode == 1 and not failed:
            raise RunDidNotFinish(
                f"the test command exited with 1 but reports no failed test\n{tail}")
        return passed, failed


def load_history() -> list[dict]:
    if HISTORY_PATH.exists():
        try:
            data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []
    return []


def save_history(history: list[dict]) -> None:
    HISTORY_PATH.write_text(
        json.dumps(history[-MAX_HISTORY:], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    numbers = ap.add_mutually_exclusive_group()
    numbers.add_argument("--no-run", action="store_true", help="skip running the suite")
    numbers.add_argument("--junit", type=Path, metavar="XML",
                         help="read the JUnit report of a run that finished, "
                              "instead of running the suite")
    ap.add_argument("--timeout", type=float,
                    default=os.environ.get("TEST_GRAPH_TIMEOUT") or DEFAULT_TIMEOUT,
                    help=f"seconds the suite may take (default {DEFAULT_TIMEOUT}, "
                         "or TEST_GRAPH_TIMEOUT)")
    ap.add_argument("--json", action="store_true", help="emit JSON to stdout")
    args = ap.parse_args(argv)
    have_results = not args.no_run

    source_files = [rel(p) for p in find_source_files()]
    mapping = build_map()
    covered = [s for s in source_files if s in mapping]
    uncovered = [s for s in source_files if s not in mapping]
    pct = len(covered) * 100 // max(len(source_files), 1)

    results = {"passed": 0, "failed": 0, "ok": None}
    if have_results:
        # before anything is written: no result, no history record and no graph
        try:
            passed, failed = (read_junit(args.junit) if args.junit
                              else run_tests(args.timeout))
        except RunDidNotFinish as e:
            sys.exit(f"Error: {e}\nNothing written: TEST_GRAPH.md and the history "
                     "are unchanged.")
        results = {"passed": passed, "failed": failed, "ok": failed == 0}

    # history + trend
    hist = load_history()
    prev = hist[-1] if hist else None
    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "coverage%": pct,
        "passed": results["passed"],
        "failed": results["failed"],
    }
    if have_results:
        hist.append(record)
        save_history(hist)
    trend = ""
    if prev:
        d = pct - prev.get("coverage%", pct)
        # not "→0%": that was read as a coverage of zero
        trend = f" (שינוי / change: {d:+d})" if d else " (ללא שינוי / unchanged)"

    if args.json:
        print(json.dumps({
            "coverage%": pct, "covered": covered, "uncovered": uncovered,
            "map": mapping, "results": {k: results[k] for k in ("passed", "failed", "ok")},
        }, ensure_ascii=False, indent=2))
        return

    L = []
    L.append("# Test Coverage Graph")
    L.append("")
    L.append(f"_נוצר אוטומטית ב: {datetime.now().strftime('%Y-%m-%d %H:%M')}_")
    L.append("")
    L.append("## סיכום / Summary")
    L.append("")
    L.append("| מדד / Metric | ערך / Value |")
    L.append("|---|---|")
    L.append(f"| קבצי קוד / source files | {len(source_files)} |")
    L.append(f"| מכוסים / covered | {len(covered)} |")
    L.append(f"| ללא טסט / uncovered | {len(uncovered)} |")
    L.append(f"| כיסוי / coverage | {pct}%{trend} |")
    if have_results:
        L.append(f"| טסטים עוברים / passing | {results['passed']} ✅ |")
        L.append(f"| טסטים נכשלים / failing | {results['failed']} ❌ |")
    L.append("")

    L.append("## מיפוי קוד → טסטים / Source → Tests")
    L.append("")
    L.append("| קובץ קוד / source | קובץ טסט / test |")
    L.append("|---|---|")
    for src in sorted(mapping):
        for tf in sorted(mapping[src]):
            L.append(f"| `{src}` | `{tf}` |")
    L.append("")

    if uncovered:
        L.append("## קבצים ללא טסטים (לפי עדיפות) / Uncovered (by priority)")
        L.append("")
        L.append("| עדיפות / priority | קובץ / file |")
        L.append("|---|---|")
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        ranked = sorted(((order[priority(s)[0]], priority(s), s) for s in uncovered),
                        key=lambda x: (x[0], x[2]))
        for _, (label, icon), src in ranked:
            L.append(f"| {icon} {label} | `{src}` |")
        L.append("")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "TEST_GRAPH.md").write_text("\n".join(L), encoding="utf-8")
    counts = (f"{results['passed']} passed / {results['failed']} failed"
              if have_results else "tests not run")
    print(f"Wrote {OUT_DIR / 'TEST_GRAPH.md'} — coverage {pct}%{trend}, {counts}")


if __name__ == "__main__":
    main()
