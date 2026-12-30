#!/usr/bin/env python3
"""SwiftBar menu bar widget for pr-auto-review queue and progress."""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

STATE_DIR = Path.home() / ".local" / "state" / "pr-auto-review"
STATE_FILE = STATE_DIR / "state.json"
LOCK_FILE = STATE_DIR / "run.lock"
LOG_FILE = STATE_DIR / "launchd.log"
CACHE_FILE = STATE_DIR / "queue-cache.json"
PR_AUTO_REVIEW_BIN = Path.home() / ".local" / "bin" / "pr-auto-review"
NIGHTLY_AUDIT_LATEST_FILE = Path.home() / ".local" / "state" / "nightly-audit" / "latest.json"
NIGHTLY_AUDIT_BIN = Path.home() / ".local" / "bin" / "nightly-audit"
FACTORY_TRIAGE_DIR = Path.home() / ".local" / "state" / "factory-triage"
FACTORY_TRIAGE_LATEST_FILE = FACTORY_TRIAGE_DIR / "latest.json"
FACTORY_TRIAGE_LOCK_FILE = FACTORY_TRIAGE_DIR / "run.lock"
FACTORY_TRIAGE_LOG_FILE = FACTORY_TRIAGE_DIR / "launchd.log"
FACTORY_TRIAGE_BIN = Path.home() / ".local" / "bin" / "factory-triage"

CACHE_TTL_SECONDS = 90
FALLBACK_AVG_SECONDS = 90.0
MAX_TITLE_CHARS = 58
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
TIMESTAMP_FMT = "%Y-%m-%d %H:%M:%S"


def clean_text(text: str, max_len: int = MAX_TITLE_CHARS) -> str:
    cleaned = " ".join((text or "").replace("|", "/").split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def fmt_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    if total < 60:
        return f"{total}s"
    mins, secs = divmod(total, 60)
    if mins < 60:
        return f"{mins}m {secs:02d}s" if secs else f"{mins}m"
    hours, rem_mins = divmod(mins, 60)
    return f"{hours}h {rem_mins:02d}m"


PROJECT_LABELS = {
    "backend": "EventX",
    "webapp": "EventX",
    "mobile": "EventX",
    "onetrick": "OneTrick",
    "onetrickui": "OneTrick",
}


def project_label(key: str) -> str:
    short = short_key(key)
    repo = short.split("#", 1)[0]
    return PROJECT_LABELS.get(repo.lower(), "")


def display_key(key: str) -> str:
    short = short_key(key)
    proj = project_label(key)
    return f"{proj} · {short}" if proj else short


def short_key(key: str) -> str:
    return key.split(":", 1)[-1]


def short_pr_id(key: str) -> str:
    pr_num = f"#{key.rsplit('#', 1)[-1]}" if "#" in key else short_key(key)
    proj = project_label(key)
    return f"{proj} {pr_num}" if proj else pr_num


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


def is_runner_locked() -> bool:
    return is_lock_held(LOCK_FILE)


def parse_ts(raw: str) -> float | None:
    try:
        return dt.datetime.strptime(raw, TIMESTAMP_FMT).timestamp()
    except ValueError:
        return None


def parse_log(log_path: Path = LOG_FILE) -> tuple[dict[str, Any] | None, float, list[dict[str, Any]]]:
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
        and is_runner_locked()
        and not (last_done_key == last_reviewing["key"] and last_done_ts >= last_reviewing["started_at"])
    ):
        active = last_reviewing

    return active, avg_seconds, list(reversed(recent[-MAX_RECENT_ITEMS:]))


def load_state() -> dict[str, Any]:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"prs": {}}


def read_cache() -> tuple[list[dict[str, Any]], float]:
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data["items"], float(data.get("fetched_at") or 0.0)
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return [], 0.0


def refresh_cache() -> tuple[list[dict[str, Any]], float, str | None]:
    env = os.environ.copy()
    env["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{Path.home() / '.local/bin'}:{env.get('PATH', '')}"
    try:
        res = subprocess.run(
            [str(PR_AUTO_REVIEW_BIN), "--list", "--json"],
            capture_output=True,
            text=True,
            timeout=25,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], 0.0, str(exc)

    if res.returncode != 0:
        err = (res.stderr or res.stdout or f"exit {res.returncode}").strip().splitlines()[0]
        return [], 0.0, err

    try:
        items = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        return [], 0.0, f"invalid json: {exc}"

    now = time.time()
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"fetched_at": now, "items": items}, indent=2) + "\n", encoding="utf-8")
        tmp.replace(CACHE_FILE)
    except OSError:
        pass
    return items, now, None


def get_queue(force: bool = False) -> tuple[list[dict[str, Any]], float, str | None]:
    items, fetched_at = read_cache()
    if force or not fetched_at or (time.time() - fetched_at) >= CACHE_TTL_SECONDS:
        fresh, fresh_at, err = refresh_cache()
        if err is None:
            return fresh, fresh_at, None
        return items, fetched_at, err
    return items, fetched_at, None


def load_nightly_audit_latest() -> dict[str, Any] | None:
    try:
        data = json.loads(NIGHTLY_AUDIT_LATEST_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def load_factory_triage_latest() -> dict[str, Any] | None:
    try:
        data = json.loads(FACTORY_TRIAGE_LATEST_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def fmt_iso_age(raw: str | None, now: float) -> str:
    if not raw:
        return ""
    try:
        ts = dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
        return f"{fmt_duration(now - ts)} ago"
    except ValueError:
        return ""


def render_factory_section(now: float, muted: str, warn: str, err_color: str) -> None:
    factory = load_factory_triage_latest()
    hook_running = is_lock_held(FACTORY_TRIAGE_LOCK_FILE)
    status_suffix = "running now" if hook_running else "idle"
    if not hook_running and factory:
        age = fmt_iso_age(factory.get("updated_at"), now)
        trig = factory.get("trigger") or "scheduled"
        status_suffix = f"{trig} · {age}" if age else trig

    print(menu_item(f"Factory · YouTrack (OT) · {status_suffix}", color=muted, size="12"))
    if not factory:
        print(menu_item("No triage snapshot yet", color=muted, size="12"))
    else:
        counts = factory.get("counts") or {}
        errs = factory.get("errors") or []
        summary = (
            f"Active {counts.get('active', 0)} · Ready {counts.get('ready', 0)} · "
            f"Blocked {counts.get('blocked', 0)} · Human {counts.get('human_review', 0)}"
        )
        summary_color = err_color if errs else None
        print(menu_item(summary, color=summary_color, size="12"))

        epics = factory.get("focus_epics") or []
        if epics:
            print(menu_item(f"Focus Epics ({len(epics)})", color=muted, size="12"))
            for ep in epics:
                prio = ep.get("priority") or "Normal"
                print(
                    menu_item(
                        f"{ep['id']} [{prio}] {clean_text(ep.get('summary') or '', 42)}",
                        href=ep.get("url") or None,
                        prefix="--",
                    )
                )

        for label, key, item_color in (
            ("Active", "active", None),
            ("Ready", "ready", None),
            ("Blocked", "blocked", warn),
            ("Needs Human", "human_review", warn),
        ):
            rows = factory.get(key) or []
            if not rows:
                continue
            print(menu_item(f"{label} ({len(rows)})", color=item_color, size="12"))
            for row in rows:
                sub = f"[{row['subsystem']}] " if row.get("subsystem") else ""
                extra = ""
                if key == "blocked" and row.get("blockers"):
                    extra = f" (by {', '.join(row['blockers'])})"
                print(
                    menu_item(
                        f"{row['id']} {sub}{clean_text(row.get('summary') or '', 38)}{extra}",
                        href=row.get("url") or None,
                        prefix="--",
                    )
                )

    print(menu_item("Run Factory Triage Now", bash="/opt/homebrew/bin/python3", param1=str(FACTORY_TRIAGE_BIN), param2="--trigger", param3="manual", terminal="true", size="12"))
    print(menu_item("Dry-Run Factory Triage", bash="/opt/homebrew/bin/python3", param1=str(FACTORY_TRIAGE_BIN), param2="--dry-run", param3="--trigger", param4="manual", terminal="true", size="12"))
    if FACTORY_TRIAGE_LOG_FILE.exists():
        print(menu_item("Open factory-triage.log", bash="/usr/bin/open", param1=str(FACTORY_TRIAGE_LOG_FILE), terminal="false", size="12"))


def menu_item(label: str, *, href: str | None = None, color: str | None = None, prefix: str = "", **extra: str) -> str:
    params = []
    if href:
        params.append(f"href={href}")
    if color:
        params.append(f"color={color}")
    for key, value in extra.items():
        params.append(f"{key}={value}")
    suffix = f" | {' '.join(params)}" if params else ""
    return f"{prefix}{label}{suffix}"


def main() -> int:
    force = "--refresh" in sys.argv[1:]
    items, fetched_at, cache_err = get_queue(force=force)
    if force:
        return 0

    state = load_state()
    active, avg_seconds, recent = parse_log()
    now = time.time()

    url_by_key = {item["key"]: item.get("url") or "" for item in items if isinstance(item, dict) and "key" in item}
    active_key = active["key"] if active else None

    eligible = [item for item in items if not item.get("skip")]
    waiting_queue = [item for item in eligible if item.get("key") != active_key]
    waiting_ci = [item for item in items if item.get("skip") and str(item.get("reason") or "").startswith("ci-")]
    drafts = [item for item in items if item.get("skip") and item.get("reason") == "draft"]
    at_limit = [item for item in items if item.get("skip") and item.get("reason") == "review-limit"]
    approved_ready = [
        item for item in items
        if not item.get("handed_off")
        and item.get("reason") != "draft"
        and str(item.get("verdict") or "") in ("Approve", "Approve with comments")
    ]

    quota_notes = []
    for label, field in (("codex", "codex_quota_resume_at"), ("agy", "quota_resume_at")):
        resume_at = float(state.get(field) or 0)
        if resume_at > now:
            quota_notes.append(f"{label} paused {fmt_duration(resume_at - now)}")

    total_remaining = len(waiting_queue) + (1 if active else 0)
    if active:
        elapsed = now - active["started_at"]
        title = f"PRs {total_remaining} · {short_pr_id(active['key'])} ({fmt_duration(elapsed)})"
        color = "#9A4A00,#FFD60A" if quota_notes else None
        sfimage = "exclamationmark.triangle" if quota_notes else "arrow.triangle.2.circlepath"
    elif total_remaining:
        suffix = " (quota)" if quota_notes else " queued"
        title = f"PRs {total_remaining}{suffix}"
        color = "#9A4A00,#FFD60A" if quota_notes else None
        sfimage = "exclamationmark.triangle" if quota_notes else "clock"
    else:
        title = "PRs 0"
        color = None
        sfimage = "checkmark.circle"

    factory_latest = load_factory_triage_latest()
    human_count = int(((factory_latest or {}).get("counts") or {}).get("human_review") or 0)
    if approved_ready:
        title = f"{title} · A:{len(approved_ready)}"
    if human_count > 0:
        title = f"{title} · H:{human_count}"
        if color is None:
            color = "#9A4A00,#FFD60A"

    print(menu_item(title, color=color, sfimage=sfimage))
    print("---")

    muted = "#3A3A3C,#D1D1D6"
    warn = "#9A4A00,#FFD60A"
    err_color = "#B3261E,#FF6961"

    cache_age = f"updated {fmt_duration(now - fetched_at)} ago" if fetched_at else "no queue cache yet"
    print(menu_item(f"PR Auto-Review · ~{fmt_duration(avg_seconds)}/PR avg · {cache_age}", color=muted, size="12"))
    if cache_err:
        print(menu_item(f"Refresh error: {clean_text(cache_err, 60)}", color=err_color, size="12"))
    for note in quota_notes:
        print(menu_item(f"Quota: {note}", color=warn, size="12"))

    print("---")
    if active:
        elapsed = now - active["started_at"]
        est_left = max(0.0, avg_seconds - elapsed)
        print(menu_item(f"In Progress (elapsed {fmt_duration(elapsed)}, ~{fmt_duration(est_left)} left)", color=muted, size="12"))
        print(
            menu_item(
                f"{display_key(active['key'])} · {active['focus']}",
                href=url_by_key.get(active["key"]) or None,
            )
        )
        print(menu_item(clean_text(active["title"]), size="12", color=muted, prefix="  "))
        print("---")

    print(menu_item(f"Queued ({len(waiting_queue)})", color=muted, size="12"))
    if not waiting_queue:
        print(menu_item("None queued", color=muted))
    else:
        active_remaining = max(0.0, avg_seconds - (now - active["started_at"])) if active else 0.0
        for idx, item in enumerate(waiting_queue):
            eta = active_remaining + (idx * avg_seconds)
            pass_num = int(item.get("review_count") or 0) + 1
            max_rev = int(item.get("max_reviews") or 3)
            label = f"{idx + 1}. {display_key(item['key'])} · pass {pass_num}/{max_rev} · ~{fmt_duration(eta)}"
            print(menu_item(label, href=item.get("url") or None))
            print(menu_item(clean_text(item.get("title") or ""), size="11", color=muted, prefix="   "))

    if waiting_ci:
        print("---")
        print(menu_item(f"Waiting on CI ({len(waiting_ci)})", color=warn))
        for item in waiting_ci:
            print(
                menu_item(
                    f"{display_key(item['key'])} [{item['reason']}] {clean_text(item.get('title') or '', 42)}",
                    href=item.get("url") or None,
                    prefix="--",
                )
            )

    if drafts:
        print("---")
        print(menu_item(f"Drafts ({len(drafts)})", color=muted))
        for item in drafts:
            print(
                menu_item(
                    f"{display_key(item['key'])} {clean_text(item.get('title') or '', 48)}",
                    href=item.get("url") or None,
                    prefix="--",
                )
            )

    if approved_ready:
        print("---")
        print(menu_item(f"Approved — Ready for You ({len(approved_ready)})", color="#1E6B3A,#4ADE80"))
        for item in approved_ready:
            tag = str(item.get("verdict") or "Approve")
            print(
                menu_item(
                    f"{display_key(item['key'])} [{tag}] {clean_text(item.get('title') or '', 42)}",
                    href=item.get("url") or None,
                    prefix="--",
                )
            )

    if at_limit:
        print("---")
        print(menu_item(f"Handed Off / At Limit ({len(at_limit)})", color=muted))
        for item in at_limit:
            tag = "handed off" if item.get("handed_off") else (item.get("verdict") or "done")
            print(
                menu_item(
                    f"{display_key(item['key'])} [{tag}] {clean_text(item.get('title') or '', 42)}",
                    href=item.get("url") or None,
                    prefix="--",
                )
            )

    if recent:
        print("---")
        print(menu_item("Recently Finished", color=muted, size="12"))
        for rec in recent:
            tag = "handed off" if rec["handed_off"] else rec["verdict"]
            print(
                menu_item(
                    f"{rec['ts_str']}  {display_key(rec['key'])} · pass {rec['pass']} · {clean_text(tag, 22)}",
                    href=url_by_key.get(rec["key"]) or None,
                    size="12",
                )
            )

    print("---")
    render_factory_section(now, muted, warn, err_color)

    print("---")
    audit = load_nightly_audit_latest()
    print(menu_item("Nightly Audit", color=muted, size="12"))
    if audit and audit.get("summary_path"):
        err_count = int(audit.get("error_count") or 0)
        suffix = f", {err_count} err" if err_count else ""
        label = f"{audit.get('date', 'latest')} · {audit.get('report_count', 0)} reports{suffix}"
        print(menu_item(label, bash="/usr/bin/open", param1=str(audit["summary_path"]), terminal="false", size="12"))
    else:
        print(menu_item("No audit report yet", color=muted, size="12"))
    print(menu_item("Run Nightly Audit Now", bash="/opt/homebrew/bin/python3", param1=str(NIGHTLY_AUDIT_BIN), terminal="true", size="12"))

    print("---")
    script = str(Path(__file__).resolve())
    print(menu_item("Refresh Queue Now", bash="/opt/homebrew/bin/python3", param1=script, param2="--refresh", terminal="false", refresh="true"))
    print(menu_item("Open launchd.log", bash="/usr/bin/open", param1=str(LOG_FILE), terminal="false"))
    print(menu_item("Run Dry-Run in Terminal", bash="/opt/homebrew/bin/python3", param1=str(PR_AUTO_REVIEW_BIN), param2="--dry-run", terminal="true"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
