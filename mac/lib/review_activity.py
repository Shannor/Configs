"""Read the local PR reviewer log and lock for status displays."""
from __future__ import annotations

import datetime as dt
import fcntl
import os
import re
import statistics
import time
from pathlib import Path
from typing import Any

FALLBACK_AVG_SECONDS = 90.0
MAX_RECENT_ITEMS = 6

REVIEWING_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\] Reviewing (?P<key>\S+) \((?P<sha>[^,]+), (?P<focus>[^,]+), (?P<reviewers>[^)]+)\): (?P<title>.*)$"
)
DONE_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\] (?:Posted review (?P<posted_pass>\d+)|Approved review (?P<approved_pass>\d+)|Completed review (?P<done_pass>\d+)|ERROR reviewing) (?P<key>\S+)"
)
DONE_DETAIL_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\] (?P<verb>Posted|Approved|Completed) review (?P<pass>\d+) on (?P<key>\S+) \((?P<focus>[^,)]+)(?:, [^)]+)?\): (?P<detail>.*)$"
)
METRICS_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\] Review metrics (?P<key>\S+) \((?P<sha>[^)]+)\): reviewer=\S+ outcome=(?P<outcome>\S+) elapsed_seconds=(?P<elapsed>[\d.]+)"
)
FIXING_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\] Auto-fixing (?P<threads>\d+) thread\(s\) on (?P<key>\S+) \((?P<title>.*)\)\.\.\.$"
)
FIX_DONE_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\] (?:Pushed auto-fix commit \S+ to|Paused automated review and fixes on|ERROR auto-fixing|Failed to \S+) (?P<key>\S+?):?(?=\s|$)"
)
TIMESTAMP_FMT = "%Y-%m-%d %H:%M:%S"


def is_lock_held(lock_path: Path) -> bool:
    if not lock_path.exists():
        return False
    try:
        with lock_path.open("r", encoding="utf-8") as fp:
            try:
                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
            return False
    except OSError:
        return False


def parse_ts(raw: str) -> float | None:
    try:
        return dt.datetime.strptime(raw, TIMESTAMP_FMT).timestamp()
    except ValueError:
        return None


def parse_log(log_path: Path, lock_path: Path) -> tuple[dict[str, Any] | None, float, list[dict[str, Any]]]:
    """Return (active_review, avg_seconds, recent_completed)."""
    if not log_path.is_file():
        return None, FALLBACK_AVG_SECONDS, []

    try:
        with log_path.open("rb") as fp:
            fp.seek(0, os.SEEK_END)
            size = fp.tell()
            fp.seek(max(0, size - 256_000))
            chunk = fp.read().decode("utf-8", errors="replace")
    except OSError:
        return None, FALLBACK_AVG_SECONDS, []

    lines = chunk.splitlines()
    if size > 256_000 and lines:
        lines = lines[1:]

    elapsed_by_run: dict[tuple[str, str, str], float] = {}
    recent: list[dict[str, Any]] = []
    last_reviewing: dict[str, Any] | None = None
    last_done_key: str | None = None
    last_done_ts: float = 0.0

    for line in lines:
        if m := METRICS_RE.match(line):
            ts_str = m.group("ts")
            run_key = (m.group("key"), m.group("sha"), ts_str[:16])
            elapsed = float(m.group("elapsed"))
            if elapsed > 0:
                elapsed_by_run[run_key] = max(elapsed_by_run.get(run_key, 0.0), elapsed)
            continue

        if m := REVIEWING_RE.match(line):
            ts = parse_ts(m.group("ts")) or time.time()
            last_reviewing = {
                "key": m.group("key"),
                "sha": m.group("sha"),
                "focus": m.group("focus"),
                "reviewers": m.group("reviewers"),
                "title": m.group("title"),
                "started_at": ts,
            }
            continue

        if m := DONE_DETAIL_RE.match(line):
            ts = parse_ts(m.group("ts")) or 0.0
            key = m.group("key")
            last_done_key = key
            last_done_ts = ts
            detail = m.group("detail")
            verdict = "Approve" if m.group("verb") == "Approved" else ""
            if not verdict:
                vm = re.search(r"verdict=([^,]+)", detail)
                verdict = vm.group(1).strip() if vm else detail
            recent.append({
                "key": key,
                "pass": m.group("pass"),
                "verb": m.group("verb"),
                "verdict": verdict,
                "handed_off": "handed off to human" in detail,
                "ts_str": m.group("ts")[11:16],
                "ts": ts,
            })
            continue

        if m := DONE_RE.match(line):
            last_done_key = m.group("key")
            last_done_ts = parse_ts(m.group("ts")) or 0.0

    samples = list(elapsed_by_run.values())[-30:]
    avg_seconds = statistics.mean(samples) if samples else FALLBACK_AVG_SECONDS

    active: dict[str, Any] | None = None
    if (
        last_reviewing
        and is_lock_held(lock_path)
        and not (last_done_key == last_reviewing["key"] and last_done_ts >= last_reviewing["started_at"])
    ):
        active = last_reviewing

    return active, avg_seconds, list(reversed(recent[-MAX_RECENT_ITEMS:]))


def parse_fix_log(log_path: Path, lock_path: Path) -> dict[str, Any] | None:
    """Return active auto-fix run dict when pr-auto-fix holds its lock."""
    if not is_lock_held(lock_path) or not log_path.is_file():
        return None
    try:
        with log_path.open("rb") as fp:
            fp.seek(0, os.SEEK_END)
            size = fp.tell()
            fp.seek(max(0, size - 64_000))
            chunk = fp.read().decode("utf-8", errors="replace")
    except OSError:
        return None

    lines = chunk.splitlines()
    if size > 64_000 and lines:
        lines = lines[1:]

    last_fixing: dict[str, Any] | None = None
    last_done_key: str | None = None
    last_done_ts: float = 0.0
    for line in lines:
        if m := FIXING_RE.match(line):
            last_fixing = {
                "key": m.group("key"),
                "threads": int(m.group("threads")),
                "title": m.group("title"),
                "started_at": parse_ts(m.group("ts")) or time.time(),
            }
            continue
        if m := FIX_DONE_RE.match(line):
            last_done_key = m.group("key")
            last_done_ts = parse_ts(m.group("ts")) or 0.0

    if last_fixing and not (last_done_key == last_fixing["key"] and last_done_ts >= last_fixing["started_at"]):
        return last_fixing
    return None


WEBHOOK_POST_RE = re.compile(r'\[pr-webhook\] "POST /(?P<provider>github|bitbucket) HTTP/[\d.]+" (?P<code>\d+)')
WEBHOOK_DIAG_RE = re.compile(r"\[pr-webhook\] 401 rejected (?P<detail>.*)$")


def webhook_health(log_path: Path) -> dict[str, dict[str, Any]]:
    """Return trailing 401 rejection counts and latest diagnostic per webhook provider."""
    if not log_path.is_file():
        return {}
    try:
        with log_path.open("rb") as fp:
            fp.seek(0, os.SEEK_END)
            size = fp.tell()
            fp.seek(max(0, size - 128_000))
            chunk = fp.read().decode("utf-8", errors="replace")
    except OSError:
        return {}

    lines = chunk.splitlines()
    if size > 128_000 and lines:
        lines = lines[1:]

    counts: dict[str, int] = {}
    last_diag: dict[str, str] = {}
    for line in lines:
        if m := WEBHOOK_DIAG_RE.search(line):
            detail = m.group("detail")
            if detail.startswith("provider=github"):
                last_diag["github"] = detail
            elif detail.startswith("provider=bitbucket"):
                last_diag["bitbucket"] = detail
            continue
        if m := WEBHOOK_POST_RE.search(line):
            provider = m.group("provider")
            code = int(m.group("code"))
            if code == 401:
                counts[provider] = counts.get(provider, 0) + 1
            elif 200 <= code < 300:
                counts[provider] = 0
                last_diag.pop(provider, None)

    return {
        provider: {"count": count, "detail": last_diag.get(provider, "")}
        for provider, count in counts.items()
        if count > 0
    }
