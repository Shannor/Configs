#!/usr/bin/env python3
"""Read-only view of the local review, harness, and audit outputs."""
from __future__ import annotations

import argparse
import datetime as dt
import errno
import json
import plistlib
import re
import subprocess
import sys
import time
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import harness_core
import pr_handoffs
from factory_status import active_cap_items, blocked_work, focus_epic_ids
from factory_pipeline import (
    PHASES,
    PROJECT_TICKET_PREFIXES,
    PROJECT_YOUTRACK_PREFIXES,
    STAGES,
    TICKET,
    filter_snapshot_for_project,
    pickup_hold_reasons,
    pipeline_rows,
    pr_in_project,
)
from review_activity import is_lock_held, parse_fix_log, parse_log, webhook_health

STATE = Path.home() / ".local" / "state"
FLAGS_BIN = Path.home() / ".local" / "bin" / "onetrick-flags"
FLAGS_CACHE = STATE / "onetrick-flags" / "cache.json"
FLAG_NAME_RE = re.compile(r"^ENABLE_[A-Z0-9_]+$")
FLAG_SERVICES = ("onetrick", "onetrickui")
DEFAULT_PICKUP_POLICY = {"max_active_tickets": 2, "allow_subsystems": ["Backend", "UI"]}
HERE = Path(__file__).resolve().parent
PORT = 8765
PROJECT_NAMES = {
    "eventx": "EventX",
    "gruntt": "Gruntt",
    "onetrick": "OneTrick",
    "13tenants": "13 Tenants",
}
PIPELINE_STEPS = (
    ("ready", "Pickup", "Ready tickets"),
    ("agent", "Agent runs", "Runner and harness activity"),
    ("pr", "PR & CI", "Open PRs and checks"),
    ("review", "Automated review", "Queued and running"),
    ("signoff", "Sign Off", "Human review and merge"),
    ("fix", "Fix", "Human fixes after review"),
)
PIPELINE_DETAIL = {key: (name, stages) for key, name, stages in PHASES} | {
    "changes": ("Recent change requests", ("Recent change requests",)),
    "all": ("All stages", STAGES),
}
HARNESS_PROJECT = {"onetrick": "onetrick", "eventx-ui": "eventx"}
HARNESSES = {harness: PROJECT_NAMES[project] for harness, project in HARNESS_PROJECT.items()}
REPORT_NAME = re.compile(r"(?:SUMMARY|[\w.-]+)\.md")
STATE_KEY = re.compile(r"(onetrick|eventx-ui)/([0-9a-f]{12})")
WORKTREE_IDES = {
    "backend": ("GoLand", "com.jetbrains.goland"),
    "ui": ("WebStorm", "com.jetbrains.WebStorm"),
}
TERMINAL_COLOR = re.compile(r"(?:\x1b|\\u001b)\[[0-?]*[ -/]*[@-~]", re.IGNORECASE)


def h(value):
    return escape(str(value or ""), quote=True)


def short_detail(value):
    cleaned = TERMINAL_COLOR.sub("", str(value or "")).replace("\\n", " ")
    cleaned = " ".join(cleaned.split())
    return cleaned if len(cleaned) <= 220 else cleaned[:217].rstrip() + "…"


def handoff_preview(value):
    text = str(value or "").replace("\\n", "\n")
    question = re.search(r"^[ \t]*\*{0,2}Question:\*{0,2}[ \t]*\n?[ \t]*(.+)$", text, re.MULTILINE | re.IGNORECASE)
    return short_detail(question[1] if question else text).replace("**", "")


def read_snapshot(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def outbound(url, label):
    if isinstance(url, str):
        try:
            parsed = urlsplit(url)
            if parsed.scheme == "https" and parsed.netloc:
                return f'<a class="ticket" href="{h(url)}" target="_blank" rel="noopener noreferrer">{h(label)}</a>'
        except ValueError:
            pass
    return f'<span class="ticket">{h(label)}</span>'


def timestamp(value):
    try:
        return dt.datetime.fromisoformat(value).astimezone().strftime("%b %d · %H:%M")
    except (TypeError, ValueError):
        return "Time unavailable"


def checkout_paths(state):
    repos = state.get("repos") or ({"ui": state["repo"]} if state.get("repo") else {})
    return {role: Path(path) for role, path in repos.items() if isinstance(path, str) and path}


def ide_button(key, role, path):
    if role not in WORKTREE_IDES or not path.is_absolute() or not (path / ".git").exists():
        return ""
    name, _ = WORKTREE_IDES[role]
    return f'''<form class="ide-action" method="post" action="/worktree/{key}/open/{role}">
        <button type="submit" aria-label="Open checkout in {name}">{name}</button></form>'''


def worktrees():
    records = []
    for harness in HARNESSES:
        for path in (STATE / "agent-harnesses" / harness).glob("*.json"):
            key = f"{harness}/{path.stem}"
            if not STATE_KEY.fullmatch(key):
                continue
            state = read_snapshot(path)
            paths = checkout_paths(state)
            if not paths or not all(path.is_dir() for path in paths.values()):
                continue
            stages = state.get("stages", {})
            updated = max((stage.get("updated_at", "") for stage in stages.values()), default="")
            records.append((updated, key, state))
    return sorted(records, key=lambda record: record[:2], reverse=True)


def load_pickup_policy():
    policy = dict(DEFAULT_PICKUP_POLICY)
    raw = read_snapshot(Path.home() / ".config" / "factory-pickup" / "config.json")
    if isinstance(raw.get("max_active_tickets"), int) and raw["max_active_tickets"] > 0:
        policy["max_active_tickets"] = raw["max_active_tickets"]
    if isinstance(raw.get("allow_subsystems"), list) and all(isinstance(s, str) for s in raw["allow_subsystems"]):
        policy["allow_subsystems"] = raw["allow_subsystems"]
    return policy


def ticket_urls(snapshot):
    urls = {}
    for section in ("focus_epics", "active", "ready", "blocked", "human_review", "needs_detail"):
        for item in snapshot.get(section) or []:
            if isinstance(item, dict) and item.get("id") and item.get("url"):
                urls[item["id"].upper()] = item["url"]
    return urls


def link_tickets(text, urls):
    escaped = h(text)
    if not urls:
        return escaped

    def replace(match):
        ticket_id = match.group(0).upper()
        url = urls.get(ticket_id)
        if not url:
            return match.group(0)
        try:
            parsed = urlsplit(url)
            if parsed.scheme == "https" and parsed.netloc:
                return f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer">{match.group(0)}</a>'
        except ValueError:
            pass
        return match.group(0)

    return TICKET.sub(replace, escaped)


def active_rows(snapshot, pickup=None):
    epics = focus_epic_ids(snapshot)
    rows = []
    for item in snapshot.get("active") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        ticket = item["id"]
        stage = item.get("stage") or "Active"
        subsystem = item.get("subsystem") or ""
        attempt = (pickup or {}).get(ticket) if isinstance(pickup, dict) else None
        pr_url = attempt.get("pr_url") if isinstance(attempt, dict) else None
        pr_link = outbound(pr_url, "Open PR") if pr_url else ""
        meta_parts = [outbound(item.get("url"), ticket), f'<span class="pill">{h(stage)}</span>']
        if ticket in epics:
            meta_parts.append('<span class="subtle">Epic · not counted</span>')
        if subsystem:
            meta_parts.append(f'<span class="subtle">{h(subsystem)}</span>')
        if pr_link:
            meta_parts.append(pr_link)
        rows.append(f'''<li class="attention-row">
            <div><div class="issue-meta">{"".join(meta_parts)}</div>
            <p class="issue-title">{h(item.get("summary"))}</p></div>
        </li>''')
    return rows


def blocked_rows(snapshot, pickup_policy=None, pickup=None):
    urls = ticket_urls(snapshot)
    rows = []
    seen = set()
    for item in blocked_work(snapshot):
        ticket = item.get("id")
        if not ticket or ticket in seen:
            continue
        seen.add(ticket)
        blockers = ", ".join(item.get("blockers") or [])
        detail = f'<p class="subtle">Waiting on {link_tickets(blockers, urls)}</p>' if blockers else ""
        rows.append(f'''<li class="attention-row">
            <div><div class="issue-meta">{outbound(item.get("url"), ticket)}
            <span class="pill">Blocked</span></div>
            <p class="issue-title">{h(item.get("summary"))}</p>{detail}</div>
        </li>''')
    if pickup_policy:
        for item in snapshot.get("ready") or []:
            ticket = item.get("id")
            if not ticket or ticket in seen:
                continue
            reasons = pickup_hold_reasons(item, snapshot, pickup_policy, pickup)
            if not reasons:
                continue
            seen.add(ticket)
            detail = "".join(f'<p class="subtle">{link_tickets(reason, urls)}</p>' for reason in reasons)
            rows.append(f'''<li class="attention-row">
                <div><div class="issue-meta">{outbound(item.get("url"), ticket)}
                <span class="pill">Pickup hold</span></div>
                <p class="issue-title">{h(item.get("summary"))}</p>{detail}</div>
            </li>''')
    return rows


def report_dates():
    root = STATE / "nightly-audit" / "reports"
    dates = []
    for path in root.glob("*/SUMMARY.md"):
        try:
            date = dt.date.fromisoformat(path.parent.name)
        except ValueError:
            continue
        if path.parent.name == date.isoformat() and not path.parent.is_symlink() and not path.is_symlink():
            dates.append(date)
    return sorted(dates, reverse=True)


def fmt_elapsed(started_ts):
    seconds = max(0, int(round(time.time() - started_ts)))
    if seconds < 60:
        return f"{seconds}s"
    mins, secs = divmod(seconds, 60)
    return f"{mins}m {secs:02d}s" if secs else f"{mins}m"


def working_now_panel(project=None):
    review_dir = STATE / "pr-auto-review"
    fix_dir = STATE / "pr-auto-fix"
    pickup_dir = STATE / "factory-pickup"
    triage_dir = STATE / "factory-triage"
    cache = read_snapshot(review_dir / "queue-cache.json")
    pr_urls = {pr["key"]: pr.get("url") for pr in (cache.get("items") or []) if isinstance(pr, dict) and pr.get("key") and pr.get("url")}

    def in_scope(pr):
        if project:
            return pr_in_project(pr, project)
        return any(pr_in_project(pr, key) for key in PROJECT_NAMES)

    entries = []
    active_review, _, _ = parse_log(review_dir / "launchd.log", review_dir / "run.lock")
    if active_review and in_scope(active_review):
        key = active_review["key"]
        label = key.split(":", 1)[-1]
        elapsed = fmt_elapsed(active_review["started_at"])
        entries.append(("Reviewing", pr_urls.get(key), label, active_review.get("title") or "", f"{active_review.get('focus') or 'PR review'} · {elapsed}"))

    active_fix = parse_fix_log(fix_dir / "launchd.log", fix_dir / "run.lock")
    if active_fix and in_scope(active_fix):
        key = active_fix["key"]
        label = key.split(":", 1)[-1]
        elapsed = fmt_elapsed(active_fix["started_at"])
        entries.append(("Fixing PR", pr_urls.get(key), label, active_fix.get("title") or "", f"{active_fix['threads']} thread(s) · {elapsed}"))
    elif is_lock_held(fix_dir / "run.lock") and project is None:
        entries.append(("Fixing PR", None, "pr-auto-fix", "Checking open PR threads", "running"))

    pickup_prefixes = (
        tuple(prefix for prefixes in PROJECT_TICKET_PREFIXES.values() for prefix in prefixes)
        if project is None
        else PROJECT_TICKET_PREFIXES.get(project, ())
    )
    legacy_lock, project_locks = pickup_lock_state(pickup_dir)
    active_prefixes = tuple(prefix for prefix in pickup_prefixes if legacy_lock or prefix.rstrip("-") in project_locks)
    if active_prefixes:
        attempts = read_snapshot(pickup_dir / "state.json").get("attempts") or {}
        in_prog = sorted(
            [
                (attempt.get("started_at") or "", ticket, attempt)
                for ticket, attempt in attempts.items()
                if isinstance(attempt, dict)
                and attempt.get("status") == "in_progress"
                and ticket.upper().startswith(active_prefixes)
            ],
            reverse=True,
        )
        if in_prog:
            for _, ticket, attempt in in_prog:
                agent_label = attempt.get("agent")
                detail = f"{agent_label} · coding" if agent_label else "coding"
                try:
                    started_ts = dt.datetime.fromisoformat(attempt["started_at"]).timestamp()
                    detail = f"{detail} · {fmt_elapsed(started_ts)}"
                except (KeyError, TypeError, ValueError):
                    pass
                ticket_url = (
                    f"https://stayintheloop.atlassian.net/browse/{ticket}"
                    if ticket.upper().startswith("EX-")
                    else f"https://gruntt.youtrack.cloud/issue/{ticket}"
                )
                entries.append(("Coding", ticket_url, ticket, attempt.get("branch") or attempt.get("summary") or "", detail))
        elif project is None:
            entries.append(("Coding", None, "factory-pickup", "Preparing next ticket", "running"))

    if (project is None or project in PROJECT_YOUTRACK_PREFIXES) and is_lock_held(triage_dir / "run.lock"):
        entries.append(("Triaging", None, "factory-triage", "Syncing YouTrack board", "running"))

    local_entries = []
    now_ts = time.time()
    harness_cutoff = 15 * 60
    edit_cutoff = 5 * 60
    for updated, key, state in worktrees():
        harness = key.split("/", 1)[0]
        if project and HARNESS_PROJECT.get(harness) != project:
            continue
        edit_ts = 0.0
        dirty_count = 0
        for checkout in checkout_paths(state).values():
            if not (checkout / ".git").exists():
                continue
            try:
                proc = subprocess.run(
                    ["git", "-C", str(checkout), "status", "--porcelain"],
                    capture_output=True, text=True, timeout=2,
                )
                if proc.returncode != 0:
                    continue
                for line in proc.stdout.splitlines():
                    rel = line[3:].strip().split(" -> ")[-1].strip('"')
                    if not rel:
                        continue
                    dirty_count += 1
                    fp = checkout / rel
                    if fp.is_file():
                        edit_ts = max(edit_ts, fp.stat().st_mtime)
            except (OSError, subprocess.SubprocessError):
                continue
        stage_ts = 0.0
        if updated:
            try:
                stage_ts = dt.datetime.fromisoformat(updated).timestamp()
            except (TypeError, ValueError):
                pass
        editing_now = dirty_count > 0 and 0 <= (now_ts - edit_ts) <= edit_cutoff
        recent_stage = stage_ts > 0 and 0 <= (now_ts - stage_ts) <= harness_cutoff
        if not (editing_now or recent_stage):
            continue
        ticket = state.get("ticket_id") or state.get("branch") or HARNESSES.get(harness, harness)
        branch = state.get("branch") or " / ".join(dict.fromkeys((state.get("branches") or {}).values()))
        if editing_now:
            detail = f"Editing files ({dirty_count} changed) · {fmt_elapsed(edit_ts)} ago"
        else:
            stages = state.get("stages") or {}
            stage_summary = " · ".join(f"{name}: {s.get('status', '?')}" for name, s in stages.items() if isinstance(s, dict))
            age_label = fmt_elapsed(stage_ts)
            detail = f"{stage_summary} · {age_label} ago" if stage_summary else f"{age_label} ago"
        local_entries.append((key, ticket, branch, detail))

    total_count = len(entries) + len(local_entries)
    dot_cls = "working-dot busy" if entries else ("working-dot local" if local_entries else "working-dot")
    parts = []
    if entries:
        rows = "".join(
            f'<li class="attention-row"><div class="issue-meta"><span class="pill flag-pill-on">{h(kind)}</span>'
            f'{outbound(url, label)}<span class="subtle review-verdict">{h(detail)}</span></div>'
            f'{f"<p class=\"issue-title\">{h(title)}</p>" if title else ""}</li>'
            for kind, url, label, title, detail in entries
        )
        parts.append(f'<ul class="attention-list">{rows}</ul>')
    if local_entries:
        local_rows = "".join(
            f'<li class="attention-row"><div class="issue-meta"><span class="pill">Local agent</span>'
            f'<a class="ticket" href="/worktree/{h(key)}">{h(ticket)}</a>'
            f'<span class="subtle review-verdict">{h(detail)}</span></div>'
            f'{f"<p class=\"issue-title\">{h(branch)}</p>" if branch else ""}</li>'
            for key, ticket, branch, detail in local_entries
        )
        parts.append(f'<div class="working-subgroup"><h3>Working locally (last 15m)</h3><ul class="attention-list">{local_rows}</ul></div>')
    content = "".join(parts) or '<p class="empty">All agents idle — watching PR review, PR auto-fix, ticket pickup, and local harness activity.</p>'
    notices = []
    for provider, info in sorted(webhook_health(STATE / "pr-webhook" / "launchd.log").items()):
        detail = f" ({info['detail']})" if info.get("detail") else ""
        notices.append(
            f'<p class="notice">Webhook auth failing: {info["count"]} recent {provider.title()} POST(s) rejected with 401{h(detail)}.</p>'
        )
    notice_html = "".join(notices)
    return f'''<section class="panel working-panel" id="working-now" data-live-panel>
        <div class="panel-head"><h2><span class="{dot_cls}" aria-hidden="true"></span>Working now</h2><span class="count">{total_count}</span></div>
        {notice_html}{content}</section>'''


def up_next_panel(project=None, limit=3):
    pickup_cfg = read_snapshot(Path.home() / ".config" / "factory-pickup" / "config.json")
    pickup_state = read_snapshot(STATE / "factory-pickup" / "state.json")
    attempts = pickup_state.get("attempts") or {}
    skip_tickets = {str(t).strip().upper() for t in (pickup_cfg.get("skip_tickets") or []) if str(t).strip()}
    allowed_subsystems = set(pickup_cfg.get("allow_subsystems") or ["Backend", "UI"])
    agents = [str(a).strip().lower() for a in (pickup_cfg.get("agents") or ["codex", "agy"]) if str(a).strip()]
    last_agent = str(pickup_state.get("last_agent") or "").strip().lower()
    next_agent_idx = (agents.index(last_agent) + 1) % len(agents) if (agents and last_agent in agents) else 0
    prio_order = {"show-stopper": 0, "critical": 1, "major": 2, "normal": 3, "minor": 4}

    ready_rows = []
    if project is None or project in PROJECT_YOUTRACK_PREFIXES:
        yt = read_snapshot(STATE / "factory-triage" / "latest.json")
        if project:
            yt = filter_snapshot_for_project(yt, project)
        ready_rows.extend(r for r in (yt.get("ready") or []) if isinstance(r, dict))
    if project in (None, "eventx"):
        ex = read_snapshot(STATE / "factory-triage" / "eventx.json")
        ready_rows.extend(r for r in (ex.get("ready") or []) if isinstance(r, dict))

    eligible = []
    for row in ready_rows:
        tid = str(row.get("id") or "")
        if not tid or tid.upper() in skip_tickets or tid in attempts:
            continue
        if str(row.get("subsystem") or "") not in allowed_subsystems:
            continue
        tags = set(row.get("tags") or [])
        if tags & {"needs-more-detail", "handoff:human-review", "handoff:qa", "handoff:blocked"}:
            continue
        readiness = row.get("readiness") or {}
        if readiness and not readiness.get("ready", False):
            continue
        eligible.append(row)

    def sort_key(r):
        prio = prio_order.get(str(r.get("priority") or "").strip().casefold(), 3)
        tid = str(r.get("id") or "")
        m = re.search(r"(\d+)$", tid)
        return (prio, int(m.group(1)) if m else 999999, tid)

    eligible.sort(key=sort_key)
    shown = eligible[:limit]
    if shown:
        items = []
        for idx, row in enumerate(shown):
            tid = str(row.get("id") or "")
            url = row.get("url") or (
                f"https://stayintheloop.atlassian.net/browse/{tid}"
                if tid.upper().startswith("EX-")
                else f"https://gruntt.youtrack.cloud/issue/{tid}"
            )
            sub = str(row.get("subsystem") or "")
            prio = str(row.get("priority") or "")
            agent = agents[(next_agent_idx + idx) % len(agents)] if agents else "codex"
            meta = " · ".join(x for x in (sub, prio, f"next: {agent}") if x)
            items.append(
                f'<li class="attention-row"><div class="issue-meta">{outbound(url, tid)}'
                f'<span class="subtle review-verdict">{h(meta)}</span></div>'
                f'<p class="issue-title">{h(row.get("summary") or "")}</p></li>'
            )
        body = f'<ul class="attention-list">{"".join(items)}</ul>'
    else:
        body = '<p class="empty">No eligible tickets waiting in Ready (after local skip list and attempted tickets).</p>'
    return f'''<section class="panel working-panel" id="up-next" data-live-panel>
        <div class="panel-head"><div><h2>Up next</h2><p>Next eligible Ready tickets for factory-pickup</p></div><span class="count">{len(eligible)}</span></div>
        {body}</section>'''


def flags_panel():
    cache = read_snapshot(FLAGS_CACHE)
    services = cache.get("services") or {}
    errors = cache.get("errors") or []
    updated = timestamp(cache.get("updated_at")) if cache.get("updated_at") else "Not loaded yet"
    rows = []
    for svc in FLAG_SERVICES:
        for name, val in (services.get(svc) or {}).items():
            if not FLAG_NAME_RE.fullmatch(str(name)):
                continue
            pill_cls = "pill flag-pill-on" if val == "true" else "pill flag-pill-off"
            next_val = "false" if val == "true" else "true"
            btn_label = "Disable" if val == "true" else "Enable"
            rows.append(f'''<li class="flag-row">
                <div class="flag-info">
                    <div class="issue-meta"><span class="flag-name">{h(name)}</span><span class="{pill_cls}">{h(val)}</span></div>
                    <p class="subtle">{h(svc)}</p>
                </div>
                <form class="ide-action" method="post" action="/flags/toggle">
                    <input type="hidden" name="service" value="{h(svc)}">
                    <input type="hidden" name="flag" value="{h(name)}">
                    <input type="hidden" name="value" value="{next_val}">
                    <button type="submit">{btn_label}</button>
                </form>
            </li>''')
    err_html = "".join(f'<p class="notice">{h(err)}</p>' for err in errors)
    body = f'<ul class="clean-list">{"".join(rows)}</ul>' if rows else '<p class="empty">Click Refresh to load live Cloud Run flags.</p>'
    return f'''<section class="panel" id="feature-flags" data-live-panel>
        <div class="panel-head"><div><h2>Feature flags</h2><p>Cloud Run · {updated}</p></div>
        <form class="ide-action" method="post" action="/flags/refresh"><button type="submit">Refresh</button></form></div>
        {err_html}{body}</section>'''


def pickup_lock_state(directory):
    return (
        is_lock_held(directory / "run.lock"),
        tuple(path.stem.split(".", 1)[1].upper() for path in sorted(directory.glob("run.*.lock")) if is_lock_held(path)),
    )


def snapshot_revision():
    review = STATE / "pr-auto-review"
    fix = STATE / "pr-auto-fix"
    pickup = STATE / "factory-pickup"
    triage = STATE / "factory-triage"
    audit = STATE / "nightly-audit"
    files = [
        review / "queue-cache.json", review / "state.json", review / "launchd.log",
        fix / "state.json", fix / "launchd.log",
        pickup / "state.json", Path.home() / ".config" / "factory-pickup" / "config.json",
        STATE / "pr-webhook" / "launchd.log",
        FLAGS_CACHE,
        triage / "latest.json", triage / "eventx.json",
        audit / "latest.json", audit / "reports",
    ]
    for harness in HARNESSES:
        files.extend(sorted((STATE / "agent-harnesses" / harness).glob("*.json")))
    files.extend(sorted(pr_handoffs.ROOT.glob("*.json")))
    revision = []
    for path in files:
        try:
            info = path.stat()
            revision.append((path, info.st_ino, info.st_mtime_ns, info.st_size))
        except OSError:
            revision.append((path,))
    return (
        revision,
        is_lock_held(review / "run.lock"),
        is_lock_held(fix / "run.lock"),
        pickup_lock_state(pickup),
        is_lock_held(triage / "run.lock"),
    )


def page(title, body, *, section="pipeline", live=False, pipeline=False):
    nav_links = []
    for key, path, label in (("pipeline", "/", "Pipeline"), ("jobs", "/jobs", "Jobs"), ("audits", "/audits", "Audits")):
        current = ' aria-current="page"' if key == section else ""
        nav_links.append(f'<a href="{path}"{current}>{label}</a>')
    live_script = '<script src="/live.js" defer></script>' if live else ""
    graph_scripts = (
        '<script src="/vendor/cytoscape-3.35.1.min.js" defer></script>'
        '<script src="/pipeline.js" defer></script>'
        if pipeline else ""
    )
    live_status = '<span id="live-status" role="status" hidden></span>' if live else ""
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)} · Factory desk</title><link rel="stylesheet" href="/style.css">{graph_scripts}{live_script}</head>
<body><header class="topbar"><div class="shell bar-inner">
<a class="brand" href="/"><span class="mark" aria-hidden="true"></span>Factory desk</a>
<nav aria-label="Factory navigation">{"".join(nav_links)}</nav>{live_status}
</div></header><main class="shell{' pipeline-shell' if pipeline else ''}">{body}</main></body></html>'''


def load_activity(project, snapshot, trees):
    review_dir = STATE / "pr-auto-review"
    fix_dir = STATE / "pr-auto-fix"
    cache = read_snapshot(review_dir / "queue-cache.json")
    reviews = read_snapshot(review_dir / "state.json").get("prs") or {}
    active, _, _ = parse_log(review_dir / "launchd.log", review_dir / "run.lock")
    active_fix = parse_fix_log(fix_dir / "launchd.log", fix_dir / "run.lock")
    def in_scope(pr):
        if project:
            return pr_in_project(pr, project)
        return any(pr_in_project(pr, key) for key in PROJECT_NAMES)

    queue = [pr for pr in (cache.get("items") or []) if isinstance(pr, dict) and in_scope(pr)]
    if active and not in_scope(active):
        active = None
    if active_fix and not in_scope(active_fix):
        active_fix = None
    fetched = cache.get("fetched_at")
    if type(fetched) not in (int, float):
        fetched = None
    now = dt.datetime.now(dt.timezone.utc)
    records = pr_handoffs.records()
    cached_keys = {(pr.get("key") or "").casefold() for pr in queue}
    for normalized, record in records.items():
        key = record["key"]
        if record.get("status") != "held" or normalized in cached_keys or not in_scope(record):
            continue
        try:
            updated = dt.datetime.fromisoformat(record["updated_at"]).timestamp()
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            continue
        if updated > (fetched or now.timestamp() - 2 * 86400):
            queue.append({"key": key, "title": record.get("title"), "url": record.get("url")})
    handoffs = {}
    for pr in queue:
        key = pr.get("key") or ""
        record = records.get(key.casefold())
        if record:
            handoffs[key] = record
        elif reviews.get(key, {}).get("human_review_required") or reviews.get(key, {}).get("handed_off"):
            handoffs[key] = {"status": "held"}
    pickup_dir = STATE / "factory-pickup"
    raw_attempts = read_snapshot(pickup_dir / "state.json").get("attempts") or {}
    if project is None:
        pickup = raw_attempts
    elif project in PROJECT_TICKET_PREFIXES:
        prefixes = PROJECT_TICKET_PREFIXES[project]
        pickup = {k: v for k, v in raw_attempts.items() if k.upper().startswith(prefixes)}
    else:
        pickup = None
    pickup_policy = load_pickup_policy() if project in PROJECT_YOUTRACK_PREFIXES else None
    legacy_lock, project_locks = pickup_lock_state(pickup_dir)
    groups = pipeline_rows(
        snapshot, trees, queue, reviews, active, now,
        pickup=pickup, pickup_locked=legacy_lock, pickup_locked_projects=project_locks,
        cached_at=fetched, handoffs=handoffs, pickup_policy=pickup_policy,
        active_fix=active_fix,
    )
    try:
        cached_at = timestamp(dt.datetime.fromtimestamp(fetched, dt.timezone.utc).isoformat())
    except (TypeError, ValueError, OverflowError, OSError):
        cached_at = "No PR snapshot yet"
    return groups, cached_at


def human_handoff_rows(groups, snapshot):
    handoffs = list(groups.get("Needs human review", []))
    handed_off_tickets = {row[0] for row in (*handoffs, *groups.get("Needs human fix", [])) if row[0]}
    for issue in snapshot.get("human_review", []):
        ticket = issue.get("id")
        if ticket and ticket not in handed_off_tickets:
            handoffs.append((ticket, issue.get("summary"), "Ticket handoff", issue.get("url"), None, None))
            handed_off_tickets.add(ticket)
    return handoffs


def review_priority(groups):
    handoffs = groups.get("Needs human review", [])
    approvals = groups.get("Ready for sign-off", [])
    fixes = [row for stage in PIPELINE_DETAIL["fix"][1] for row in groups.get(stage, [])]

    def rows(items, preview):
        return "".join(
            f'<li class="attention-row"><div class="issue-meta">{f"<span>{h(ticket)}</span>" if ticket and pr else ""}'
            f'{outbound(url, pr or ticket)}<span class="subtle review-verdict">{h(short_detail(detail))}</span></div>'
            f'<p class="issue-title">{h(preview(title))}</p></li>'
            for ticket, title, detail, url, _, pr in items
        )

    sections = []
    for label, items, disclosure, preview in (
        ("Human decisions", handoffs, "more-handoffs", handoff_preview),
        ("Sign Off", approvals, "more-pr-approvals", short_detail),
        ("Fix", fixes, "more-pr-fixes", short_detail),
    ):
        if not items:
            continue
        more = ""
        if len(items) > 3:
            more = (
                f'<details class="more" data-disclosure="{disclosure}"><summary>Show {len(items) - 3} more</summary>'
                f'<ul class="attention-list">{rows(items[3:], preview)}</ul></details>'
            )
        sections.append(f'<section class="priority-group"><h3>{label}</h3><ul class="attention-list">{rows(items[:3], preview)}</ul>{more}</section>')
    content = "".join(sections) or '<p class="empty">No decisions, sign-offs, or fixes in the current snapshots.</p>'
    return f'''<section class="panel priority-panel" id="your-review" data-live-panel>
        <div class="panel-head"><h2>Needs you</h2><span class="count">{len(handoffs) + len(approvals) + len(fixes)}</span></div>
        {content}</section>'''


def pipeline_url(project, phase=None):
    path = f'/{project or ""}'
    return f"{path}?phase={phase}" if phase else path


def pipeline_intro(project, phase):
    scopes = [(None, "All projects"), *PROJECT_NAMES.items()]
    links = "".join(
        f'<a href="{pipeline_url(key, phase)}"' + (' aria-current="page"' if key == project else "") + f'>{label}</a>'
        for key, label in scopes
    )
    return f'''<section class="intro pipeline-intro" id="pipeline-intro" data-live-panel><div><h1>Factory pipeline</h1>
        <p>See where automation is running and where it needs a hand.</p></div>
        <nav class="project-scope" aria-label="Project scope">{links}</nav></section>'''


def pipeline_strip(project, groups, phase):
    steps = []
    for key, name, description in PIPELINE_STEPS:
        _, stage_names = PIPELINE_DETAIL[key]
        count = sum(len(groups.get(stage, [])) for stage in stage_names)
        current = ' aria-current="true"' if phase == key else ""
        steps.append(f'''<a class="pipeline-step" href="{pipeline_url(project, key)}"{current}>
            <strong>{count}<span class="sr-only"> items in </span></strong>
            <span><span class="pipeline-label">{name}</span><small class="pipeline-caption">{description}</small></span></a>''')
    exceptions = []
    for key in ("pickup", "human", "changes"):
        name, stages = PIPELINE_DETAIL[key]
        count = sum(len(groups.get(stage, [])) for stage in stages)
        if count or phase == key:
            current = ' aria-current="true"' if phase == key else ""
            exceptions.append(f'<a href="{pipeline_url(project, key)}"{current}>{name} ({count})</a>')
    current = ' aria-current="true"' if phase == "all" else ""
    return f'''<section class="pipeline-strip" id="pipeline" data-live-panel aria-labelledby="pipeline-heading">
        <div class="pipeline-heading"><h2 id="pipeline-heading">Work by stage</h2><div class="pipeline-links">
        {''.join(exceptions)}<a href="{pipeline_url(project, 'all')}"{current}>All stages</a></div></div>
        <ol class="pipeline-flow">{"".join(f'<li>{step}</li>' for step in steps[:-2])}
        <li class="pipeline-outcomes"><div role="group" aria-label="Review outcomes">{"".join(steps[-2:])}</div></li></ol></section>'''


def pipeline_map(project, groups, phase):
    steps = []
    for key in (*(key for key, _, _ in PIPELINE_STEPS), "human", "pickup"):
        name, stage_names = PIPELINE_DETAIL[key]
        count = sum(len(groups.get(stage, [])) for stage in stage_names)
        current = ' aria-current="true"' if phase == key else ""
        steps.append(f'''<li class="step-{key}"><a class="pipeline-step" data-stage="{key}" href="{pipeline_url(project, key)}"{current}>
            <strong>{count}<span class="sr-only"> items in </span></strong>
            <span class="pipeline-label">{h(name)}</span></a></li>''')
    return f'''<section class="panel pipeline-detail" id="pipeline-detail" data-live-panel>
        <details class="more" data-disclosure="pipeline-map"><summary>Detailed pipeline map</summary>
        <div class="pipeline-map">
            <div class="pipeline-topology">
                <div class="pipeline-canvas" data-pipeline-canvas aria-hidden="true"></div>
                <ul class="pipeline-nodes" aria-label="Filter work by stage">{"".join(steps)}</ul>
            </div>
            <p class="sr-only">Ready work goes to an agent, then PR and CI, then review. Approved PRs go to Sign Off for human review and merge. Failed reviews go to Fix. After fixes, the PR goes through CI and review again. A request for a human decision pauses automation.</p>
            <ul class="pipeline-legend" aria-hidden="true">
                <li class="legend-forward">Forward</li><li class="legend-return">Return to work</li>
                <li class="legend-human">Human hold</li>
            </ul>
        </div></details></section>'''


def activity_panel(groups, phase, *, urls=None):
    selected_name, selected_stages = PIPELINE_DETAIL[phase]
    selected_name = next((name for key, name, _ in PIPELINE_STEPS if key == phase), selected_name)
    rows = []
    for stage in selected_stages:
        for ticket, title, detail, url, worktree, pr_label in groups.get(stage, []):
            link = outbound(url, pr_label or ticket)
            if worktree:
                ticket_url = (urls or {}).get(ticket.upper()) if ticket else None
                link = f'{outbound(ticket_url, ticket)}<a class="ticket" href="/worktree/{h(worktree)}">Worktree</a>'
            meta = f'<span class="ticket">{h(ticket)}</span>' if ticket and pr_label and not worktree else ""
            title_text = handoff_preview(title) if stage == "Needs human review" else short_detail(title)
            rows.append(f'''<li class="attention-row"><div class="issue-meta">{meta}{link}<span class="pill">{h(stage)}</span></div>
                {f'<p class="issue-title">{h(title_text)}</p>' if title_text else ''}
                {f'<p class="subtle">{link_tickets(short_detail(detail), urls)}</p>' if detail else ''}</li>''')
    body = f'<ul class="attention-list">{"".join(rows[:6])}</ul>' if rows else '<p class="empty">No activity in this stage in the saved snapshots.</p>'
    if len(rows) > 6:
        body += f'''<details class="more" data-disclosure="more-activity-{phase}"><summary>Show {len(rows) - 6} more</summary>
            <ul class="attention-list">{"".join(rows[6:])}</ul></details>'''
    return f'''<section class="panel" id="activity" data-live-panel><div class="panel-head"><h2>{selected_name}</h2>
        <span class="count">{len(rows)}</span></div>{body}</section>'''


def audit_history():
    audit = read_snapshot(STATE / "nightly-audit" / "latest.json")
    links = "".join(
        f'<li><a href="/audit/{date}">{date.strftime("%b %d, %Y")} <span aria-hidden="true">↗</span></a></li>'
        for date in report_dates()
    )
    summary = "No published audit snapshot."
    if audit:
        summary = f'{h(audit.get("report_count", 0)) or "0"} reports · {h(audit.get("error_count", 0)) or "0"} errors'
    reports = f'<ul class="audit-list">{links}</ul>' if links else '<p class="empty">No audit reports saved yet.</p>'
    return f'''<aside class="panel audit-panel" id="audits" data-live-panel><div class="panel-head"><div>
        <h2>Nightly audits</h2><p>{summary}</p></div></div>{reports}</aside>'''


def factory_health(cached_at):
    pickup_dir = STATE / "factory-pickup"
    legacy_lock, project_locks = pickup_lock_state(pickup_dir)
    if legacy_lock or project_locks:
        pickup = "Running"
    elif (pickup_dir / "state.json").is_file():
        pickup = "No active run"
    else:
        pickup = "No runner state"
    audit = read_snapshot(STATE / "nightly-audit" / "latest.json")
    reports = audit.get("report_count", 0)
    errors = audit.get("error_count", 0)
    report_label = "report" if reports == 1 else "reports"
    error_label = "error" if errors == 1 else "errors"
    audit_result = f"{reports} {report_label} · {errors} {error_label}" if audit else "No snapshot"
    return f'''<dl class="factory-health" id="factory-health" data-live-panel aria-label="Factory health">
        <div><dt>Pickup runner</dt><dd>{pickup}</dd></div>
        <div><dt>PR snapshot</dt><dd>{h(cached_at)}</dd></div>
        <div><dt>Nightly audit</dt><dd>{h(audit_result)}</dd></div></dl>'''


def pipeline_workspace(project, phase, snapshot, trees):
    groups, cached_at = load_activity(project, snapshot, trees)
    groups["Needs human review"] = human_handoff_rows(groups, snapshot)
    selected_phase = phase or "agent"
    return f'''{pipeline_intro(project, phase)}
        {pipeline_strip(project, groups, selected_phase)}
        <div class="layout pipeline-workspace">
          {activity_panel(groups, selected_phase, urls=ticket_urls(snapshot))}{review_priority(groups)}
        </div>
        {factory_health(cached_at)}
        {pipeline_map(project, groups, selected_phase)}'''


def overview(phase=None):
    triage = STATE / "factory-triage"
    snapshots = [read_snapshot(triage / name) for name in ("latest.json", "eventx.json")]
    snapshot = {
        section: [item for source in snapshots for item in (source.get(section) or [])]
        for section in ("focus_epics", "active", "ready", "blocked", "human_review", "needs_detail")
    }
    return page("Factory pipeline", f'''
{pipeline_workspace(None, phase, snapshot, worktrees())}
<div class="layout factory-support"><div>{working_now_panel()}{up_next_panel()}</div>{audit_history()}</div>''',
                live=True, pipeline=True)


def dashboard(project, phase=None):
    name = PROJECT_NAMES[project]
    has_youtrack = project in PROJECT_YOUTRACK_PREFIXES
    has_jira = project == "eventx"
    has_tracker = has_youtrack or has_jira
    if has_youtrack:
        raw_snapshot = read_snapshot(STATE / "factory-triage" / "latest.json")
        snapshot = filter_snapshot_for_project(raw_snapshot, project)
        tracker_label = "YouTrack triage"
    elif has_jira:
        snapshot = read_snapshot(STATE / "factory-triage" / "eventx.json")
        tracker_label = "Jira"
    else:
        snapshot = {}
        tracker_label = ""
    pickup_policy = load_pickup_policy() if has_youtrack else None
    raw_attempts = read_snapshot(STATE / "factory-pickup" / "state.json").get("attempts") or {}
    pickup = (
        {k: v for k, v in raw_attempts.items() if k.upper().startswith(PROJECT_YOUTRACK_PREFIXES[project])}
        if has_youtrack else None
    )
    issues = blocked_rows(snapshot, pickup_policy, pickup)
    issue_empty = "No blocked work in the latest snapshot." if snapshot else f"No {tracker_label or 'triage'} snapshot yet."
    trees = [row for row in worktrees() if HARNESS_PROJECT[row[1].split("/")[0]] == project]
    tree_rows = []
    for updated, key, state in trees:
        stages = state.get("stages", {})
        failed = sum(stage.get("status") == "fail" for stage in stages.values())
        branches = " / ".join(dict.fromkeys((state.get("branches") or {}).values()))
        label = state.get("ticket_id") or state.get("branch") or branches or "Worktree"
        harness_name = HARNESSES[key.split("/")[0]]
        stage_status = f"{failed} recorded failure{'s' if failed != 1 else ''}" if failed else f"{len(stages)} recorded stages"
        actions = "".join(ide_button(key, role, path) for role, path in checkout_paths(state).items())
        tree_rows.append(f'''<li class="line-row"><a href="/worktree/{key}"><strong>{h(label)}</strong>
            <span>{harness_name} · {timestamp(updated)}</span></a>
            <div class="worktree-actions"><span class="mono">{stage_status}</span>{actions}</div></li>''')
    issue_list = '<ul class="attention-list">' + "".join(issues) + "</ul>" if issues else f'<p class="empty">{issue_empty}</p>'
    worktree_list = '<p class="empty">No local worktree records with an available checkout.</p>'
    if tree_rows:
        worktree_list = '<ul class="clean-list">' + "".join(tree_rows[:3]) + "</ul>"
    if len(tree_rows) > 3:
        worktree_list += (
            f'<details class="more" data-disclosure="more-worktrees"><summary>Show {len(tree_rows) - 3} more worktrees</summary>'
            '<ul class="clean-list">' + "".join(tree_rows[3:]) + "</ul></details>"
        )
    active_items = active_rows(snapshot, pickup)
    counted_active = len(active_cap_items(snapshot))
    max_active = (pickup_policy or {}).get("max_active_tickets", DEFAULT_PICKUP_POLICY["max_active_tickets"])
    active_cap_label = f" · pickup cap {counted_active}/{max_active}" if has_youtrack else ""
    active_list = '<ul class="attention-list">' + "".join(active_items) + "</ul>" if active_items else '<p class="empty">No active tickets in the latest snapshot.</p>'
    active_section = f'''<section class="panel" id="active-work" data-live-panel><div class="panel-head"><div><h2>Active work</h2>
    <p>{name} · {tracker_label}{' · ' + timestamp(snapshot.get("updated_at")) if snapshot else ''}{active_cap_label}</p></div><span class="count">{len(active_items)}</span></div>
    {active_list}</section>''' if has_tracker else ""
    attention_section = f'''<section class="panel" id="attention" data-live-panel><div class="panel-head"><div><h2>Blocked work</h2>
    <p>{name} · {tracker_label}{' · ' + timestamp(snapshot.get("updated_at")) if snapshot else ''}</p></div><span class="count">{len(issues)}</span></div>
    {'<p class="notice">The triage run recorded errors. The snapshot may be incomplete.</p>' if snapshot.get("errors") else ''}
    {issue_list}</section>''' if has_tracker else ""
    worktree_section = f'''<section class="panel" id="worktrees" data-live-panel><div class="panel-head"><div><h2>Harness worktrees</h2>
    <p>Recorded checks and browser evidence</p></div><span class="count">{len(trees)}</span></div>
    {worktree_list}</section>''' if project in HARNESS_PROJECT.values() else ""
    flag_section = flags_panel() if project == "onetrick" else ""
    side = f'<div class="primary">{active_section}{attention_section}{flag_section}{worktree_section}</div>' if active_section or attention_section or flag_section or worktree_section else ""
    return page(name, f'''
{pipeline_workspace(project, phase, snapshot, trees)}
<div class="{'layout' if side else 'primary'} factory-support">
  <div>{working_now_panel(project)}{up_next_panel(project)}</div>{side}
</div>''', live=True, pipeline=True)


def worktree_page(key):
    match = STATE_KEY.fullmatch(key)
    if not match:
        return None
    harness, state_id = match.groups()
    state = read_snapshot(STATE / "agent-harnesses" / harness / f"{state_id}.json")
    if not state:
        return None
    paths = checkout_paths(state)
    current = None
    if paths and all(path.is_dir() for path in paths.values()):
        try:
            current = (harness_core.git_tree_fingerprint(paths["ui"]) if harness == "eventx-ui"
                       else harness_core.combined_fingerprint(paths))
        except (OSError, subprocess.SubprocessError, KeyError):
            pass
    title = state.get("ticket_id") or state.get("branch") or HARNESSES[harness]
    rows = []
    for name, stage in state.get("stages", {}).items():
        status = stage.get("status", "unknown")
        freshness = "Current" if current and current == stage.get("fingerprint") else "Stale" if current else "Current checkout unverified"
        details = stage.get("details") or {}
        screenshot_dir = details.get("screenshot_dir")
        evidence = f'<p class="subtle path">Screenshots: {h(screenshot_dir)}</p>' if screenshot_dir else ""
        for step in details.get("steps") or []:
            if isinstance(step, dict) and not step.get("passed"):
                evidence += f'<p class="subtle">Failed check: {h(step.get("stage") or step.get("cmd"))}</p>'
        rows.append(f'''<li class="attention-row"><div><strong>{h(name.title())}</strong>
        <p class="subtle">{h(status.title())} · {freshness} · {timestamp(stage.get("updated_at"))}</p>{evidence}</div></li>''')
    checkout = "".join(
        f'<li class="line-row"><span class="path">{h(path)}</span>{ide_button(key, role, path)}</li>'
        for role, path in paths.items()
    )
    project = HARNESS_PROJECT[harness]
    return page(title, f'''<a class="back" href="/{project}#worktrees">← {HARNESSES[harness]} worktrees</a>
    <section class="intro"><div><h1>{h(title)}</h1><p>{HARNESSES[harness]} harness</p></div></section>
    <section class="panel"><div class="panel-head"><h2>Recorded stages</h2></div>
    <ul class="attention-list">{"".join(rows)}</ul></section>
    <section class="panel detail-panel"><div class="panel-head"><h2>Checkouts</h2></div>
    <ul class="paths">{checkout}</ul></section>''')


def fmt_schedule(plist):
    parts = []
    interval = plist.get("StartInterval")
    if isinstance(interval, int) and interval > 0:
        if interval % 3600 == 0:
            parts.append(f"Every {interval // 3600}h")
        elif interval % 60 == 0:
            parts.append(f"Every {interval // 60}m")
        else:
            parts.append(f"Every {interval}s")
    cal = plist.get("StartCalendarInterval")
    cal_items = cal if isinstance(cal, list) else ([cal] if isinstance(cal, dict) else [])
    for entry in cal_items:
        if not isinstance(entry, dict):
            continue
        hour = entry.get("Hour")
        minute = entry.get("Minute", 0)
        if isinstance(hour, int):
            parts.append(f"Daily {hour:02d}:{int(minute):02d}")
    if plist.get("KeepAlive"):
        parts.append("KeepAlive")
    if plist.get("RunAtLoad"):
        parts.append("RunAtLoad")
    return " · ".join(parts) or "Manual"


def fmt_next_run(plist, pid, log_path):
    if pid:
        return ("running now" if not plist.get("KeepAlive") else "always on"), None
    now = dt.datetime.now().astimezone()
    interval = plist.get("StartInterval")
    if isinstance(interval, int) and interval > 0 and log_path:
        path = Path(log_path)
        if path.is_file():
            try:
                target_ts = path.stat().st_mtime + interval
                remaining = int(round(target_ts - time.time()))
                if remaining <= 0:
                    return "due now", target_ts
                return f"next in {fmt_elapsed(time.time() - remaining)}", target_ts
            except OSError:
                pass
    cal = plist.get("StartCalendarInterval")
    cal_items = cal if isinstance(cal, list) else ([cal] if isinstance(cal, dict) else [])
    upcoming = []
    for entry in cal_items:
        if not isinstance(entry, dict) or not isinstance(entry.get("Hour"), int):
            continue
        target = now.replace(hour=entry["Hour"], minute=int(entry.get("Minute", 0)), second=0, microsecond=0)
        if target <= now:
            target += dt.timedelta(days=1)
        upcoming.append(target)
    if upcoming:
        next_dt = min(upcoming)
        target_ts = next_dt.timestamp()
        delta = max(0, int((next_dt - now).total_seconds()))
        hours, rem = divmod(delta, 3600)
        mins = rem // 60
        return (f"next in {hours}h {mins:02d}m" if hours else f"next in {mins}m"), target_ts
    return "", None


def last_log_summary(path_str):
    if not path_str:
        return "", ""
    path = Path(path_str)
    if not path.is_file():
        return "", ""
    try:
        updated = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc).astimezone().strftime("%b %d · %H:%M")
        with path.open("rb") as fp:
            fp.seek(0, 2)
            size = fp.tell()
            fp.seek(max(0, size - 4096))
            lines = [line.strip() for line in fp.read().decode("utf-8", errors="replace").splitlines() if line.strip()]
        return updated, short_detail(lines[-1]) if lines else ""
    except OSError:
        return "", ""


def launchctl_map():
    result = {}
    try:
        proc = subprocess.run(["/bin/launchctl", "list"], capture_output=True, text=True, timeout=5)
        for line in proc.stdout.splitlines()[1:]:
            cols = line.split("\t")
            if len(cols) == 3:
                pid, exit_code, label = cols
                result[label] = (pid if pid != "-" else None, exit_code)
    except (OSError, subprocess.SubprocessError):
        pass
    return result


def jobs_page():
    loaded = launchctl_map()
    agents_dir = Path.home() / "Library" / "LaunchAgents"
    plists = sorted(agents_dir.glob("com.shannortrotty.*.plist"))
    rows = []
    for path in plists:
        is_symlink = path.is_symlink()
        try:
            data = plistlib.loads(path.read_bytes())
        except (OSError, plistlib.InvalidFileException, ValueError):
            data = {}
        label = str(data.get("Label") or path.stem)
        short_name = label.removeprefix("com.shannortrotty.")
        pid, exit_code = loaded.get(label, (None, None))
        if label not in loaded:
            status_pill = '<span class="pill">Not loaded</span>'
        elif pid:
            status_pill = f'<span class="pill flag-pill-on">Running · PID {h(pid)}</span>'
        else:
            status_pill = '<span class="pill flag-pill-off">Loaded</span>'
        symlink_pill = '<span class="pill">Symlink (TCC risk)</span>' if is_symlink else ""
        exit_note = f"exit {exit_code}" if exit_code not in (None, "0") else ("exit 0" if exit_code == "0" else "")
        schedule = fmt_schedule(data)
        prog_args = " ".join(str(a) for a in (data.get("ProgramArguments") or []))
        log_path = str(data.get("StandardOutPath") or data.get("StandardErrorPath") or "")
        log_updated, log_tail = last_log_summary(log_path)
        next_run, next_ts = fmt_next_run(data, pid, log_path) if label in loaded else ("", None)
        meta = [f'<span class="ticket">{h(short_name)}</span>', status_pill]
        if symlink_pill:
            meta.append(symlink_pill)
        if exit_note:
            meta.append(f'<span class="subtle">{h(exit_note)}</span>')
        meta.append(f'<span class="subtle">{h(schedule)}</span>')
        if next_run:
            ts_attr = f' data-next-ts="{int(next_ts)}"' if next_ts else ""
            meta.append(f'<span class="mono"{ts_attr}>{h(next_run)}</span>')
        detail_lines = []
        if prog_args:
            detail_lines.append(f'<p class="subtle path">{h(prog_args)}</p>')
        if log_tail:
            detail_lines.append(f'<p class="subtle">Last log ({h(log_updated)}): {h(log_tail)}</p>')
        elif log_path:
            detail_lines.append(f'<p class="subtle path">Log: {h(log_path)}</p>')
        rows.append(f'''<li class="attention-row"><div><div class="issue-meta">{"".join(meta)}</div>
            {"".join(detail_lines)}</div></li>''')

    agent_html = f'<ul class="attention-list">{"".join(rows)}</ul>' if rows else '<p class="empty">No com.shannortrotty.* LaunchAgents found.</p>'

    cron_lines = []
    try:
        proc = subprocess.run(["/usr/bin/crontab", "-l"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            cron_lines = [line.strip() for line in proc.stdout.splitlines() if line.strip() and not line.strip().startswith("#")]
    except (OSError, subprocess.SubprocessError):
        pass
    cron_html = (
        '<ul class="attention-list">' + "".join(f'<li class="attention-row"><p class="path">{h(line)}</p></li>' for line in cron_lines) + "</ul>"
        if cron_lines else '<p class="empty">No crontab entries configured for this user.</p>'
    )

    return page("Jobs", f'''
<section class="intro"><div><h1>Jobs</h1><p>Local LaunchAgents and cron schedules wired up on this Mac.</p></div>
<a class="refresh" href="/jobs">Refresh <span aria-hidden="true">↻</span></a></section>
<section class="panel" id="launch-agents" data-live-panel><div class="panel-head"><div><h2>LaunchAgents</h2>
<p>~/Library/LaunchAgents/com.shannortrotty.*.plist</p></div><span class="count">{len(rows)}</span></div>
{agent_html}</section>
<section class="panel detail-panel" id="cron-jobs" data-live-panel><div class="panel-head"><div><h2>Cron jobs</h2>
<p>User crontab</p></div><span class="count">{len(cron_lines)}</span></div>
{cron_html}</section>''', section="jobs", live=True)


def audits_page():
    return page("Audits", f'''
<section class="intro"><div><h1>Audits</h1><p>Saved nightly reports from this Mac.</p></div></section>
{audit_history()}''', section="audits", live=True)


def audit_page(date, name="SUMMARY.md"):
    if date not in {day.isoformat() for day in report_dates()} or not REPORT_NAME.fullmatch(name):
        return None
    directory = STATE / "nightly-audit" / "reports" / date
    path = directory / name
    if path.is_symlink():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    links = "".join(
        f'<li><a href="/audit/{date}/{h(report.name)}">{h(report.stem)}</a></li>'
        for report in sorted(directory.glob("*.md"))
        if REPORT_NAME.fullmatch(report.name) and not report.is_symlink()
    )
    return page("Nightly audit", f'''<a class="back" href="/audits">← Audits</a>
    <section class="intro"><div><h1>Nightly audit</h1><p>{date} · {h(path.stem)}</p></div></section>
    <div class="layout"><section class="panel"><pre class="report">{h(text)}</pre></section>
    <aside class="panel audit-panel"><div class="panel-head"><h2>Reports</h2></div>
    <ul class="audit-list">{links}</ul></aside></div>''', section="audits")


class DashboardHandler(BaseHTTPRequestHandler):
    def stream_updates(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        previous = None
        last_sent = 0.0
        try:
            while True:
                revision = snapshot_revision()
                now = time.monotonic()
                if revision != previous:
                    self.wfile.write(b"event: snapshots\ndata: changed\n\n")
                    previous = revision
                    last_sent = now
                elif now - last_sent >= 10:
                    self.wfile.write(b": keep-alive\n\n")
                    last_sent = now
                time.sleep(1)
        except OSError:
            pass

    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != host or self.headers.get("Origin") != f"http://{host}":
            self.send_error(403)
            return
        req_path = urlsplit(self.path).path
        if req_path == "/flags/refresh":
            try:
                subprocess.run(["/opt/homebrew/bin/python3", str(FLAGS_BIN), "list", "--refresh"], check=True, capture_output=True, timeout=60)
            except (OSError, subprocess.SubprocessError):
                self.send_error(503, "Could not refresh Cloud Run flags")
                return
            self.send_response(303)
            self.send_header("Location", "/onetrick#feature-flags")
            self.end_headers()
            return
        if req_path == "/flags/toggle":
            length = int(self.headers.get("Content-Length") or "0")
            form = parse_qs(self.rfile.read(length).decode("utf-8", errors="replace")) if length > 0 else {}
            service = (form.get("service") or [""])[0]
            flag = (form.get("flag") or [""])[0]
            value = (form.get("value") or [""])[0]
            if service not in FLAG_SERVICES or not FLAG_NAME_RE.fullmatch(flag) or value not in ("true", "false"):
                self.send_error(400, "Invalid flag parameters")
                return
            try:
                subprocess.run(["/opt/homebrew/bin/python3", str(FLAGS_BIN), "set", service, flag, value], check=True, capture_output=True, timeout=120)
            except (OSError, subprocess.SubprocessError):
                self.send_error(503, "Could not update Cloud Run flag")
                return
            self.send_response(303)
            self.send_header("Location", "/onetrick#feature-flags")
            self.end_headers()
            return
        key, separator, role = req_path.removeprefix("/worktree/").rpartition("/open/")
        if not self.path.startswith("/worktree/") or not separator or role not in WORKTREE_IDES:
            self.send_error(404)
            return
        match = STATE_KEY.fullmatch(key)
        if not match:
            self.send_error(404)
            return
        harness, state_id = match.groups()
        state = read_snapshot(STATE / "agent-harnesses" / harness / f"{state_id}.json")
        checkout = checkout_paths(state).get(role)
        if checkout is None or not checkout.is_absolute() or not (checkout / ".git").exists():
            self.send_error(404, "Checkout is unavailable")
            return
        name, bundle_id = WORKTREE_IDES[role]
        try:
            subprocess.run(
                ["/usr/bin/open", "-b", bundle_id, str(checkout)],
                check=True, capture_output=True, timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            self.send_error(503, f"Could not open {name}")
            return
        self.send_response(303)
        self.send_header("Location", f"/worktree/{key}")
        self.end_headers()

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(403)
            return
        request = urlsplit(self.path)
        path = request.path
        if path == "/events":
            if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin"):
                self.send_error(403)
                return
            self.stream_updates()
            return
        content_type = "text/html; charset=utf-8"
        if path == "/" or path[1:] in PROJECT_NAMES:
            phase = parse_qs(request.query).get("phase", [None])[0]
            phase = "signoff" if phase == "handoff" else phase
            phase = phase if phase in PIPELINE_DETAIL else None
            body = overview(phase) if path == "/" else dashboard(path[1:], phase)
        elif path == "/jobs":
            body = jobs_page()
        elif path == "/audits":
            body = audits_page()
        elif path == "/style.css":
            body = (HERE / "style.css").read_text(encoding="utf-8")
            content_type = "text/css; charset=utf-8"
        elif path in ("/live.js", "/pipeline.js", "/vendor/cytoscape-3.35.1.min.js"):
            body = (HERE / path[1:]).read_text(encoding="utf-8")
            content_type = "text/javascript; charset=utf-8"
        elif path.startswith("/worktree/"):
            body = worktree_page(path.removeprefix("/worktree/"))
        elif path.startswith("/audit/"):
            date, _, name = path.removeprefix("/audit/").partition("/")
            body = audit_page(date, name or "SUMMARY.md")
        else:
            body = None
        if body is None:
            self.send_error(404)
            return
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Factory-Desk", "1")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)


def reopen_dashboard(port):
    url = f"http://127.0.0.1:{port}/"
    try:
        with urlopen(url, timeout=2) as response:
            if response.headers.get("X-Factory-Desk") != "1":
                return False
    except (URLError, TimeoutError):
        return False
    webbrowser.open(url)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--open", action="store_true", help="Open the dashboard in your browser.")
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE and args.open and reopen_dashboard(args.port):
            return
        parser.exit(1, f"Could not start Factory desk: {exc}\n")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Factory desk at {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
