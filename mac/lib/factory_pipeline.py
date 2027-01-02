"""Combine observed Factory signals without inferring unrecorded agent activity."""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict

from factory_status import active_cap_items

TICKET = re.compile(r"(?<![A-Z0-9])(?:OT|EX|GTT|13T)-\d+(?![A-Z0-9])", re.IGNORECASE)
PHASES = (
    ("ready", "Ready", ("Ready for pickup",)),
    ("agent", "Agent work", ("Agent working", "Harness started")),
    ("pr", "PR & CI", ("Draft PR", "PR open", "Waiting for CI")),
    ("review", "Review", ("Reviewing now", "Review queued")),
    ("outcome", "Reviewed", ("Reviewed",)),
    ("signoff", "Sign Off", ("Ready for sign-off",)),
    ("fix", "Fix", ("Needs human fix", "Changes requested")),
    ("changes", "Changes requested", ("Changes requested", "Recent change requests")),
    ("human", "Human decisions", ("Needs human review",)),
    ("pickup", "Pickup issues", ("Pickup failed", "Pickup interrupted")),
)
STAGES = tuple(dict.fromkeys(stage for _, _, stages in PHASES for stage in stages))
PROJECT_REPOS = {
    "eventx": ("backend", "webapp", "mobile", "landing", "release-notes"),
    "gruntt": ("landing-page", "cloudflare-gateway", "canonical-logger", "sattchel"),
    "onetrick": ("oneTrick", "oneTrickUI"),
    "13tenants": ("landing-site",),
}
PROJECT_YOUTRACK_PREFIXES = {
    "gruntt": ("GTT-",),
    "onetrick": ("OT-",),
    "13tenants": ("13T-",),
}
PROJECT_TICKET_PREFIXES = {
    "eventx": ("EX-",),
    "gruntt": ("GTT-",),
    "onetrick": ("OT-",),
    "13tenants": ("13T-",),
}


def filter_snapshot_for_project(snapshot, project):
    if not snapshot or not project:
        return snapshot or {}
    prefixes = PROJECT_YOUTRACK_PREFIXES.get(project)
    if not prefixes:
        return {}
    filtered = dict(snapshot)
    for section in ("focus_epics", "active", "ready", "blocked", "human_review", "needs_detail", "promotions"):
        items = snapshot.get(section)
        if isinstance(items, list):
            filtered[section] = [
                item for item in items
                if isinstance(item, dict) and str(item.get("id") or "").upper().startswith(prefixes)
            ]
    return filtered


def pr_in_project(pr, project):
    key = pr.get("key") or ""
    repo = pr.get("repo") or key.partition(":")[2].partition("#")[0]
    return repo.casefold() in {name.casefold() for name in PROJECT_REPOS[project]}


def ticket_for_pr(pr):
    for value in (pr.get("source_branch"), pr.get("title")):
        tickets = {match.upper() for match in TICKET.findall(value or "")}
        if tickets:
            return next(iter(tickets)) if len(tickets) == 1 else None
    return None


def review_stage(pr, review, active, handoff=None):
    head = pr.get("head_sha")
    reason = pr.get("reason") or ""
    review_head = review.get("head_sha") or pr.get("reviewed_head_sha")
    current_review = bool(head and review_head == head)
    verdict = review.get("verdict") or pr.get("verdict")
    needs_fix = verdict == "Request changes" and not review.get("human_review_required")
    if pr.get("is_draft") or reason == "draft":
        return "Draft PR", ""
    if handoff and handoff.get("status") == "held":
        if handoff.get("source") == "review" and needs_fix and (current_review or not head):
            return "Needs human fix", handoff.get("reason") or "Automated review handed the fixes to a human"
        return "Needs human review", handoff.get("reason") or "Automation paused for your answer"
    if active and active["key"] == pr["key"] and (not head or head.startswith(active["sha"])):
        return "Reviewing now", active["focus"]
    if not handoff and review.get("human_review_required"):
        return "Needs human review", "Blocking human review"
    if not handoff and current_review and review.get("handed_off", pr.get("handed_off")):
        if needs_fix:
            return "Needs human fix", "Automated review handed the fixes to a human"
        return "Needs human review", verdict or ""
    if pr.get("changes_requested"):
        return "Changes requested", "PR has an open change request"
    if current_review and review.get("status") != "review_complete":
        if verdict == "Request changes":
            return "Changes requested", "Automated review requested fixes"
        if verdict in ("Approve", "Approve with comments") and not reason.startswith("ci-"):
            return "Ready for sign-off", verdict
        if verdict and not reason.startswith("ci-"):
            return "Reviewed", verdict
    if reason.startswith("ci-"):
        return "Waiting for CI", reason.removeprefix("ci-").replace("-", " ")
    if not pr.get("skip", True):
        return "Review queued", ""
    return "PR open", reason.replace("-", " ")


def pickup_hold_reasons(item, snapshot, pickup_policy, pickup=None):
    reasons = []
    if not pickup_policy:
        return reasons
    item_project = str(item.get("id") or "").partition("-")[0].upper()
    active = [
        row for row in active_cap_items(snapshot)
        if not item_project or str(row.get("id") or "").partition("-")[0].upper() == item_project
    ]
    max_active = int(pickup_policy.get("max_active_tickets") or 2)
    if len(active) >= max_active:
        ids = ", ".join(row["id"] for row in active)
        reasons.append(f"Active cap full ({len(active)}/{max_active}): {ids}")
    allowed = pickup_policy.get("allow_subsystems") or []
    subsystem = item.get("subsystem") or ""
    if allowed and subsystem and subsystem not in allowed:
        reasons.append(f"Subsystem {subsystem} not auto-picked (allowed: {', '.join(allowed)})")
    attempt = (pickup or {}).get(item.get("id"))
    if isinstance(attempt, dict) and attempt.get("status") and attempt.get("status") not in ("in_progress", "opened_pr"):
        reasons.append(f"Already attempted ({attempt['status']})")
    return reasons


def pipeline_rows(snapshot, trees, queue, reviews, active, now, *, pickup=None, pickup_locked=False, pickup_locked_projects=(), cached_at=None, handoffs=None, pickup_policy=None, active_fix=None):
    groups = defaultdict(list)
    prs = {pr["key"]: pr for pr in queue if isinstance(pr, dict) and pr.get("key")}
    if active and active["key"] not in prs:
        prs[active["key"]] = active
    tickets_with_prs = set()
    for key, pr in prs.items():
        ticket = ticket_for_pr(pr)
        if ticket:
            tickets_with_prs.add(ticket)
        stage, detail = review_stage(pr, reviews.get(key, {}), active, (handoffs or {}).get(key))
        if stage == "Changes requested" and active_fix and active_fix.get("key") == key:
            continue  # The active fix is recorded under Agent working below.
        if pr.get("conflicting"):
            detail = f"Merge conflict · {detail}" if detail else "Merge conflict"
        url = pr.get("url") or reviews.get(key, {}).get("url")
        label = key.split(":", 1)[-1]
        groups[stage].append((
            ticket, pr.get("title"), detail, url, None, label,
        ))
        if not pr.get("changes_requested") and stage not in ("Changes requested", "Needs human review", "Needs human fix") and pr.get("last_change_request_at"):
            try:
                requested = dt.datetime.fromisoformat(pr["last_change_request_at"])
                recent = dt.timedelta(0) <= now - requested <= dt.timedelta(days=2)
            except (TypeError, ValueError):
                recent = False
            if recent:
                when = requested.astimezone().strftime("%b %d · %H:%M")
                groups["Recent change requests"].append((
                    ticket, pr.get("title"), f"Requested {when} · Current stage — {stage}", url, None, label,
                ))

    observed = set(tickets_with_prs)
    if active_fix and active_fix.get("key"):
        fix_key = active_fix["key"]
        fix_pr = prs.get(fix_key, {})
        fix_ticket = ticket_for_pr({"source_branch": fix_pr.get("source_branch"), "title": active_fix.get("title") or fix_pr.get("title")})
        if fix_ticket:
            observed.add(fix_ticket)
        fix_url = fix_pr.get("url") or reviews.get(fix_key, {}).get("url")
        threads = active_fix.get("threads")
        detail = f"Auto-fixing {threads} thread(s)" if threads else "Auto-fixing PR comments"
        groups["Agent working"].append((
            fix_ticket, active_fix.get("title") or fix_pr.get("title"), detail,
            fix_url, None, fix_key.split(":", 1)[-1],
        ))
    ticket_urls = {}
    for section in ("focus_epics", "active", "ready", "blocked", "human_review", "needs_detail"):
        for item in snapshot.get(section) or []:
            if isinstance(item, dict) and item.get("id") and item.get("url"):
                ticket_urls[str(item["id"]).upper()] = item["url"]
    attempts = {ticket: attempt for ticket, attempt in (pickup or {}).items() if isinstance(attempt, dict)}
    starts = sorted((attempt.get("started_at") or "", ticket) for ticket, attempt in attempts.items())
    running_tickets = {starts[-1][1]} if pickup_locked and starts else set()
    latest_by_project = {ticket.partition("-")[0].upper(): ticket for _, ticket in starts}
    running_tickets.update(latest_by_project[key] for key in pickup_locked_projects if key in latest_by_project)
    for ticket, attempt in attempts.items():
        if ticket in observed:
            continue
        status = attempt.get("status")
        try:
            recorded = dt.datetime.fromisoformat(attempt.get("finished_at") or attempt.get("started_at"))
            age = now - recorded
        except (TypeError, ValueError):
            continue
        if age < dt.timedelta(0) or (age > dt.timedelta(days=2) and status != "in_progress"):
            continue
        if status == "in_progress":
            stage = "Agent working" if ticket in running_tickets else "Pickup interrupted"
        elif status == "opened_pr" and attempt.get("pr_url"):
            if cached_at and cached_at >= recorded.timestamp():
                observed.add(ticket)
                continue
            stage = "PR open"
        elif status in ("needs_human", "failed"):
            stage = "Needs human review" if status == "needs_human" else "Pickup failed"
        else:
            continue
        observed.add(ticket)
        detail = recorded.astimezone().strftime("%b %d · %H:%M")
        pr_url = attempt.get("pr_url") or None
        upper_ticket = ticket.upper()
        fallback_url = ticket_urls.get(upper_ticket) or (
            f"https://stayintheloop.atlassian.net/browse/{upper_ticket}"
            if upper_ticket.startswith("EX-")
            else (
                f"https://gruntt.youtrack.cloud/issue/{upper_ticket}"
                if upper_ticket.startswith(("OT-", "13T-", "GTT-"))
                else None
            )
        )
        groups[stage].append((
            ticket, attempt.get("summary") or attempt.get("branch"), detail,
            pr_url or fallback_url, None, "Open PR" if pr_url else None,
        ))

    reviewed_at_by_ticket: dict[str, dt.datetime] = {}
    for review in reviews.values():
        if not isinstance(review, dict):
            continue
        reviewed_raw = review.get("reviewed_at")
        if not reviewed_raw:
            continue
        try:
            reviewed_dt = dt.datetime.fromisoformat(str(reviewed_raw).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        for match in TICKET.findall(str(review.get("title") or "")):
            tid = match.upper()
            prev = reviewed_at_by_ticket.get(tid)
            if prev is None or reviewed_dt > prev:
                reviewed_at_by_ticket[tid] = reviewed_dt

    for updated, key, state in trees:
        ticket = state.get("ticket_id")
        if not ticket or ticket in observed or not state.get("stages", {}).get("preflight"):
            continue
        try:
            recorded = dt.datetime.fromisoformat(updated)
            if not dt.timedelta(0) <= now - recorded <= dt.timedelta(days=2):
                continue
        except (TypeError, ValueError):
            continue
        reviewed_dt = reviewed_at_by_ticket.get(ticket.upper())
        if reviewed_dt is not None and reviewed_dt >= recorded:
            continue
        observed.add(ticket)
        branch = state.get("branch") or " / ".join(dict.fromkeys((state.get("branches") or {}).values()))
        groups["Harness started"].append((ticket, branch, "Recent local check", None, key, None))

    for item in snapshot.get("ready", []):
        ticket = item.get("id")
        if ticket and ticket not in observed and not item.get("promoted"):
            detail = " · ".join(pickup_hold_reasons(item, snapshot, pickup_policy, pickup))
            groups["Ready for pickup"].append((ticket, item.get("summary"), detail, item.get("url"), None, None))
    return groups
