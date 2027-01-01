"""Shared, durable human handoffs for the PR reviewer and auto-fix runner."""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path.home() / ".local" / "state" / "pr-handoffs"
KEY = re.compile(r"(?:github|bitbucket):[a-zA-Z0-9_.-]+#[0-9]+")


def record_path(key: str) -> Path:
    if not KEY.fullmatch(key):
        raise ValueError(f"Invalid PR key: {key}")
    return ROOT / f"{key.casefold()}.json"


def read(key: str) -> dict:
    try:
        return json.loads(record_path(key).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def records() -> dict[str, dict]:
    entries = {}
    for path in ROOT.glob("*.json"):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        key = entry.get("key")
        if isinstance(key, str) and KEY.fullmatch(key):
            entries[key.casefold()] = entry
    return entries


def is_held(key: str, legacy: dict | None = None) -> bool:
    record = read(key)
    if record:
        return record.get("status") == "held"
    return bool((legacy or {}).get("human_review_required") or (legacy or {}).get("handed_off"))


@contextlib.contextmanager
def claim(key: str):
    path = record_path(key).with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def write(key: str, record: dict) -> None:
    path = record_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(record, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def hold(key: str, *, source: str, reason: str, title: str, url: str) -> bool:
    """Persist an escalation while the caller owns the PR lock. Return whether it is new."""
    if is_held(key):
        return False
    write(key, {
        "status": "held", "key": key, "source": source, "reason": reason,
        "title": title, "url": url, "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    })
    return True


def resume(key: str, decision: str, legacy: dict) -> bool:
    """Record the human answer; leave remote reviews and comments for the human to manage."""
    if not is_held(key, legacy):
        return False
    write(key, dict(read(key), status="released", key=key, decision=decision,
                    updated_at=dt.datetime.now(dt.timezone.utc).isoformat()))
    return True


def released_decision(key: str, since: str = "") -> str:
    record = read(key)
    if record.get("status") == "released" and record.get("updated_at", "") > since:
        return str(record.get("decision") or "")
    return ""


def notify_command(key: str) -> list[str]:
    message = json.dumps(f"{key} needs your decision. Automated review and fixes are paused.")
    return ["/usr/bin/osascript", "-e", f'display notification {message} with title "Factory: PR Needs Human Review"']
