"""Shared deterministic execution, fingerprinting, browser, and ticket helpers."""
from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

WT_BIN = "/opt/homebrew/bin/wt"
YOUTRACK_BIN = "/opt/homebrew/bin/youtrack"
JIRA_BIN = "/opt/homebrew/bin/jira"
AEROXY_CDT_BIN = "/opt/homebrew/bin/chrome-devtools"
CHROME_APP_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
STATE_ROOT = Path.home() / ".local" / "state" / "agent-harnesses"

MAIN_BRANCHES = {"main", "master"}

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "]"
)

CONSOLE_LOG_RE = re.compile(r"\bconsole\.log\s*\(")
SERVER_IMPORT_RE = re.compile(r"""from\s+['"]~/\.server/""")
DEFAULT_EXPORT_FN_RE = re.compile(r"export\s+default\s+(?:async\s+)?function\s+([A-Za-z0-9_]+)")
NAMED_EXPORT_FN_RE = re.compile(r"export\s+(?:async\s+)?function\s+([A-Za-z0-9_]+)")
DEV_MOCK_RE = re.compile(r"\b(?:devMockScenario|DevMockBanner)\b")
IMPORT_META_DEV_RE = re.compile(r"\bimport\.meta\.env\.DEV\b")
FIRE_EVENT_RE = re.compile(r"\bfireEvent\.[A-Za-z0-9_]+\s*\(")
RAW_HTTP_MOCK_RE = re.compile(
    r"""(?:vi|jest)\.(?:spyOn\s*\(\s*(?:globalThis|global|window)\s*,\s*['"]fetch['"]|mock\s*\(\s*['"]axios['"]\))|(?:globalThis|global|window)\.fetch\s*=\s*(?:vi|jest)\.fn"""
)


@dataclasses.dataclass(frozen=True)
class CommandResult:
    args: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration_secs: float


def build_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    home = Path.home()
    prefix = f"/opt/homebrew/bin:/usr/local/bin:{home / '.local/bin'}:{home / '.asdf/shims'}"
    env["PATH"] = f"{prefix}:{env.get('PATH', '')}"
    if extra_env:
        env.update(extra_env)
    return env


def run_cmd(
    args: list[str],
    cwd: Path | None = None,
    input_text: str | None = None,
    timeout: int = 300,
    extra_env: dict[str, str] | None = None,
) -> CommandResult:
    start = time.monotonic()
    kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd else None,
        "text": True,
        "capture_output": True,
        "timeout": timeout,
        "env": build_env(extra_env),
    }
    if input_text is None:
        kwargs["stdin"] = subprocess.DEVNULL
    else:
        kwargs["input"] = input_text
    proc = subprocess.run(args, **kwargs)
    return CommandResult(
        args=args,
        returncode=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        duration_secs=round(time.monotonic() - start, 2),
    )


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def git_repo_root(path: Path) -> Path | None:
    res = run_cmd(["git", "-C", str(path), "rev-parse", "--show-toplevel"], timeout=15)
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return Path(res.stdout.strip())


def git_current_branch(repo: Path) -> str:
    res = run_cmd(["git", "-C", str(repo), "branch", "--show-current"], timeout=15)
    return res.stdout.strip() if res.returncode == 0 else ""


def git_head_sha(repo: Path) -> str:
    res = run_cmd(["git", "-C", str(repo), "rev-parse", "HEAD"], timeout=15)
    return res.stdout.strip() if res.returncode == 0 else ""


def git_default_base_branch(repo: Path) -> str:
    res = run_cmd(["git", "-C", str(repo), "symbolic-ref", "refs/remotes/origin/HEAD"], timeout=15)
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip().rsplit("/", 1)[-1]
    for candidate in ("main", "master"):
        chk = run_cmd(["git", "-C", str(repo), "rev-parse", "--verify", f"origin/{candidate}"], timeout=10)
        if chk.returncode == 0:
            return candidate
    return "main"


def git_tree_fingerprint(repo: Path) -> str:
    """Hash HEAD commit + working tree diffs + untracked file contents so edits invalidate stale gates."""
    hasher = hashlib.sha256()
    head = git_head_sha(repo)
    hasher.update(head.encode("utf-8"))
    hasher.update(b"\0")

    status = run_cmd(["git", "-C", str(repo), "status", "--porcelain=v1"], timeout=20)
    hasher.update(status.stdout.encode("utf-8"))
    hasher.update(b"\0")

    diff = run_cmd(["git", "-C", str(repo), "diff", "HEAD"], timeout=30)
    hasher.update(diff.stdout.encode("utf-8"))
    hasher.update(b"\0")

    untracked = run_cmd(["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard"], timeout=20)
    for rel in sorted(line.strip() for line in untracked.stdout.splitlines() if line.strip()):
        file_path = repo / rel
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        if file_path.is_file():
            try:
                hasher.update(file_path.read_bytes())
            except OSError:
                pass
        hasher.update(b"\0")

    return hasher.hexdigest()[:16]


def combined_fingerprint(repos: dict[str, Path]) -> str:
    hasher = hashlib.sha256()
    for name in sorted(repos):
        hasher.update(f"{name}:{git_tree_fingerprint(repos[name])}\n".encode("utf-8"))
    return hasher.hexdigest()[:16]


def git_changed_files(repo: Path, base_branch: str | None = None) -> list[str]:
    base = base_branch or git_default_base_branch(repo)
    changed: set[str] = set()

    for ref in (f"origin/{base}", base):
        diff_res = run_cmd(["git", "-C", str(repo), "diff", "--name-only", f"{ref}...HEAD"], timeout=20)
        if diff_res.returncode == 0:
            changed.update(line.strip() for line in diff_res.stdout.splitlines() if line.strip())
            break

    wt_res = run_cmd(["git", "-C", str(repo), "diff", "--name-only", "HEAD"], timeout=20)
    if wt_res.returncode == 0:
        changed.update(line.strip() for line in wt_res.stdout.splitlines() if line.strip())

    untracked = run_cmd(["git", "-C", str(repo), "ls-files", "--others", "--exclude-standard"], timeout=20)
    if untracked.returncode == 0:
        changed.update(line.strip() for line in untracked.stdout.splitlines() if line.strip())

    return sorted(changed)


def ensure_feature_branch(repo: Path, allow_main: bool = False) -> tuple[bool, str]:
    branch = git_current_branch(repo)
    if not branch:
        return False, f"{repo}: detached HEAD; switch to a feature worktree/branch first."
    if not allow_main and branch in MAIN_BRANCHES:
        return (
            False,
            f"{repo} is on '{branch}'. Create an isolated worktree first: wt switch --create <type>/<ticket-slug> --base=^",
        )
    return True, branch


def state_file_for(harness: str, repos: dict[str, Path]) -> Path:
    key_material = "|".join(f"{k}={repos[k].resolve()}" for k in sorted(repos))
    digest = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:12]
    return STATE_ROOT / harness / f"{digest}.json"


def load_state(state_path: Path) -> dict[str, Any]:
    if not state_path.is_file():
        return {"stages": {}, "preview": {}}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("stages", {})
            data.setdefault("preview", {})
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"stages": {}, "preview": {}}


def save_state(state_path: Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp_path.replace(state_path)


def record_stage(
    state: dict[str, Any],
    stage: str,
    passed: bool,
    fingerprint: str,
    details: dict[str, Any],
) -> None:
    state.setdefault("stages", {})[stage] = {
        "status": "pass" if passed else "fail",
        "fingerprint": fingerprint,
        "updated_at": utc_now_iso(),
        "details": details,
    }


UI_SOURCE_SUFFIXES = (".tsx", ".jsx", ".css", ".scss", ".html")
UI_MEDIA_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".webm", ".mp4", ".mov")


def _is_ui_source_file(relpath: str) -> bool:
    p = relpath.lower()
    name = os.path.basename(p)
    if any(part in f"/{p}" for part in ("/__tests__/", "/tests/", "/mocks/", "/generated/", "/gen/")):
        return False
    if any(marker in name for marker in (".test.", ".spec.", ".stories.")):
        return False
    return name.endswith(UI_SOURCE_SUFFIXES)


def _collect_browser_media_paths(entry: dict[str, Any] | None) -> list[str]:
    if not isinstance(entry, dict):
        return []
    details = entry.get("details") or {}
    candidates: list[str] = []
    for key in ("screenshot", "video"):
        val = details.get(key)
        if isinstance(val, str) and val.strip():
            candidates.append(val.strip())
    for key in ("screenshots", "videos", "media", "captures"):
        vals = details.get(key)
        if isinstance(vals, list):
            candidates.extend(str(v).strip() for v in vals if isinstance(v, str) and v.strip())
    checks = details.get("checks")
    if isinstance(checks, list):
        for chk in checks:
            if not isinstance(chk, dict):
                continue
            for key in ("screenshot", "video"):
                val = chk.get(key)
                if isinstance(val, str) and val.strip():
                    candidates.append(val.strip())
    found: list[str] = []
    for raw in dict.fromkeys(candidates):
        p = Path(raw).expanduser()
        if p.suffix.lower() in UI_MEDIA_SUFFIXES and p.is_file() and p.stat().st_size > 0:
            found.append(str(p))
    return found


def check_ui_media_evidence(
    repo: Path,
    state: dict[str, Any],
    current_fingerprint: str,
) -> tuple[str, list[str], list[str]]:
    """Deterministically verify screenshot/video evidence exists when UI files changed."""
    ui_files = [f for f in git_changed_files(repo) if _is_ui_source_file(f)]
    if not ui_files:
        return "SKIP", [], []
    browser_status, browser_entry = evaluate_stage(state, "browser", current_fingerprint)
    if browser_status != "PASS":
        return "FAIL", ui_files, []
    media = _collect_browser_media_paths(browser_entry)
    return ("PASS", ui_files, media) if media else ("FAIL", ui_files, [])


BACKEND_ARTIFACT_SUFFIXES = set(UI_MEDIA_SUFFIXES) | {".md", ".txt", ".json", ".svg", ".mmd"}


def _is_backend_source_file(path: str) -> bool:
    p = path.replace("\\", "/").lower()
    if p.endswith("_test.go"):
        return False
    return p.endswith(".go") or p.startswith("openapi/") or p in {"openapi.yaml", "openapi.yml"}


def _collect_backend_artifact_paths(state: dict[str, Any], current_fingerprint: str) -> list[str]:
    found: list[str] = []
    for stage_name in ("backend_artifacts", "artifacts", "browser", "backend"):
        status, entry = evaluate_stage(state, stage_name, current_fingerprint)
        if status != "PASS" or not isinstance(entry, dict):
            continue
        details = entry.get("details") or {}
        candidates: list[str] = []
        for key in ("artifact", "diagram", "transcript", "screenshot", "video"):
            val = details.get(key)
            if isinstance(val, str) and val.strip():
                candidates.append(val.strip())
        for key in ("artifacts", "diagrams", "transcripts", "screenshots", "videos", "media"):
            vals = details.get(key)
            if isinstance(vals, list):
                candidates.extend(str(v).strip() for v in vals if isinstance(v, str) and v.strip())
        for raw in dict.fromkeys(candidates):
            p = Path(raw).expanduser()
            if p.suffix.lower() in BACKEND_ARTIFACT_SUFFIXES and p.is_file() and p.stat().st_size > 0:
                found.append(str(p))
    return list(dict.fromkeys(found))


def check_backend_artifact_evidence(
    repo: Path,
    state: dict[str, Any],
    current_fingerprint: str,
) -> tuple[str, list[str], list[str]]:
    """Advisories when backend source/API files change without diagram, transcript, or media artifacts."""
    backend_files = [f for f in git_changed_files(repo) if _is_backend_source_file(f)]
    if not backend_files:
        return "SKIP", [], []
    artifacts = _collect_backend_artifact_paths(state, current_fingerprint)
    return ("PASS", backend_files, artifacts) if artifacts else ("FAIL", backend_files, [])


def evaluate_stage(state: dict[str, Any], stage: str, current_fingerprint: str) -> tuple[str, dict[str, Any] | None]:
    entry = (state.get("stages") or {}).get(stage)
    if not isinstance(entry, dict):
        return "PENDING", None
    if entry.get("status") != "pass":
        return "FAIL", entry
    if entry.get("fingerprint") != current_fingerprint:
        return "STALE", entry
    return "PASS", entry


def resolve_branch_port(repo: Path, fallback: int = 5173) -> int:
    if Path(WT_BIN).exists():
        res = run_cmd([WT_BIN, "step", "eval", "{{ branch | hash_port }}"], cwd=repo, timeout=10)
        if res.returncode == 0 and res.stdout.strip().isdigit():
            return int(res.stdout.strip())
    return fallback


def is_http_ready(url: str, timeout: float = 2.0) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status < 500
    except urllib.error.HTTPError as err:
        return err.code < 500
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def tail_file(path: Path, lines: int = 40) -> str:
    if not path.is_file():
        return ""
    content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(content[-lines:])


def start_tethered_process(
    cmd: list[str],
    cwd: Path,
    log_path: Path,
    health_url: str,
    timeout_secs: int = 45,
    extra_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    full_cmd = [WT_BIN, "step", "tether", "--", *cmd] if Path(WT_BIN).exists() else cmd

    with log_path.open("w", encoding="utf-8") as log_fp:
        proc = subprocess.Popen(
            full_cmd,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=build_env(extra_env),
        )

    deadline = time.monotonic() + timeout_secs
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(
                f"Process exited early (code {proc.returncode}): {' '.join(full_cmd)}\n"
                f"--- Log tail ({log_path}) ---\n{tail_file(log_path)}"
            )
        if is_http_ready(health_url):
            return {
                "pid": proc.pid,
                "cmd": full_cmd,
                "cwd": str(cwd),
                "log_file": str(log_path),
                "health_url": health_url,
                "started_at": utc_now_iso(),
            }
        time.sleep(0.5)

    stop_process(proc.pid)
    raise RuntimeError(
        f"Timed out waiting {timeout_secs}s for {health_url}\n"
        f"--- Log tail ({log_path}) ---\n{tail_file(log_path)}"
    )


def stop_process(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.killpg(pid, signal.SIGTERM)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        try:
            os.kill(pid, signal.SIGTERM)
            return True
        except OSError:
            return False


def is_pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def fetch_jira_ticket_context(ticket_id: str | None, project: str | None = None) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "tracker": "jira",
        "ticket_id": ticket_id,
        "primary": "",
        "in_play": "",
        "available": Path(JIRA_BIN).exists(),
    }
    if not ctx["available"]:
        return ctx

    proj = project or (ticket_id.split("-", 1)[0] if ticket_id and "-" in ticket_id else None)
    if ticket_id:
        res = run_cmd([JIRA_BIN, "issue", "view", ticket_id, "--comments", "5", "--plain"], timeout=20)
        if res.returncode == 0:
            ctx["primary"] = res.stdout.strip()[:4000]

    list_cmd = [JIRA_BIN, "issue", "list"]
    if proj:
        list_cmd.extend(["-p", proj])
    list_cmd.extend(["-s", "To Do", "-s", "In Progress", "-s", "In Review", "--plain", "--paginate", "0:40"])
    res = run_cmd(list_cmd, timeout=20)
    if res.returncode != 0 or not res.stdout.strip():
        fallback_cmd = [JIRA_BIN, "issue", "list"]
        if proj:
            fallback_cmd.extend(["-p", proj])
        fallback_cmd.extend(["--plain", "--paginate", "0:30"])
        res = run_cmd(fallback_cmd, timeout=20)
    if res.returncode == 0:
        ctx["in_play"] = res.stdout.strip()[:4000]
    return ctx


def fetch_youtrack_link_ids(ticket_id: str) -> tuple[list[str], list[str]]:
    res = run_cmd([YOUTRACK_BIN, "issue", "link", "list", ticket_id, "--json", "--quiet"], timeout=20)
    if res.returncode != 0 or not res.stdout.strip():
        return [], []
    try:
        links = json.loads(res.stdout)
    except json.JSONDecodeError:
        return [], []
    if not isinstance(links, list):
        return [], []

    linked: list[str] = []
    parents: list[str] = []
    for entry in links:
        if not isinstance(entry, dict):
            continue
        link_type = entry.get("linkType") or {}
        is_parent = link_type.get("name") == "Subtask" and entry.get("direction") == "INWARD"
        for issue in entry.get("issues") or []:
            issue_id = (issue.get("idReadable") or "").strip()
            if not issue_id:
                continue
            linked.append(issue_id)
            if is_parent:
                parents.append(issue_id)
    return linked, parents


def fetch_youtrack_ticket_context(ticket_id: str | None, project: str = "OT") -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "tracker": "youtrack",
        "ticket_id": ticket_id,
        "primary": "",
        "linked": {},
        "in_play": "",
        "available": Path(YOUTRACK_BIN).exists(),
    }
    if not ctx["available"]:
        return ctx

    proj = ticket_id.split("-", 1)[0] if ticket_id and "-" in ticket_id else project
    seen: set[str] = set()
    candidates: list[str] = []

    if ticket_id:
        seen.add(ticket_id)
        res = run_cmd([YOUTRACK_BIN, "issue", "view", ticket_id, "--comments", "10", "--quiet"], timeout=20)
        if res.returncode == 0:
            ctx["primary"] = res.stdout.strip()[:4000]
        linked_ids, parent_ids = fetch_youtrack_link_ids(ticket_id)
        candidates.extend(linked_ids)
        for parent_id in parent_ids:
            sibling_ids, _ = fetch_youtrack_link_ids(parent_id)
            candidates.extend(sibling_ids)

    for rel_id in candidates[:8]:
        if rel_id in seen:
            continue
        seen.add(rel_id)
        res = run_cmd([YOUTRACK_BIN, "issue", "view", rel_id, "--comments", "3", "--quiet"], timeout=20)
        if res.returncode == 0 and res.stdout.strip():
            ctx["linked"][rel_id] = res.stdout.strip()[:2000]

    list_res = run_cmd(
        [
            YOUTRACK_BIN,
            "issue",
            "list",
            "--query",
            f"project: {proj} #Unresolved",
            "--fields",
            "idReadable,Stage,Subsystem,summary",
            "--limit",
            "50",
            "--quiet",
        ],
        timeout=20,
    )
    if list_res.returncode == 0:
        ctx["in_play"] = list_res.stdout.strip()[:4000]
    return ctx


def scan_ui_hygiene(
    repo: Path,
    changed_files: list[str],
    *,
    check_server_boundary: bool = False,
    check_dev_mock_guard: bool = False,
) -> list[dict[str, Any]]:
    """Deterministic static scan on changed TypeScript/TSX files for recurring UI issues."""
    findings: list[dict[str, Any]] = []
    for rel in changed_files:
        if not rel.endswith((".ts", ".tsx")) or rel.endswith(".d.ts"):
            continue
        path = repo / rel
        if not path.is_file():
            continue
        is_test = bool(re.search(r"(?:\.test|\.spec)\.(?:ts|tsx)$", rel) or "/e2e/" in rel or rel.startswith("e2e/"))
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()

        if not is_test:
            for idx, line in enumerate(lines, 1):
                if CONSOLE_LOG_RE.search(line):
                    findings.append({"file": rel, "line": idx, "rule": "no-console-log", "message": "Remove stray console.log"})
                if EMOJI_RE.search(line) and not line.lstrip().startswith("//"):
                    findings.append({"file": rel, "line": idx, "rule": "no-emoji-ui", "message": "Emoji found in UI code"})

        if check_server_boundary and not is_test and "/components/" in f"/{rel}":
            for idx, line in enumerate(lines, 1):
                if SERVER_IMPORT_RE.search(line):
                    findings.append(
                        {"file": rel, "line": idx, "rule": "server-boundary", "message": "Do not import ~/.server/* inside components"}
                    )

        if check_dev_mock_guard and not is_test and DEV_MOCK_RE.search(text) and not IMPORT_META_DEV_RE.search(text):
            findings.append(
                {
                    "file": rel,
                    "line": 1,
                    "rule": "dev-mock-guard",
                    "message": "Dev mock UI/branch referenced without static import.meta.env.DEV guard",
                }
            )

        if not is_test and rel.endswith(".tsx") and "/routes/" not in f"/{rel}" and not rel.endswith("root.tsx"):
            m = DEFAULT_EXPORT_FN_RE.search(text)
            if m and not NAMED_EXPORT_FN_RE.search(text):
                findings.append(
                    {
                        "file": rel,
                        "line": 1,
                        "rule": "named-exports",
                        "message": f"Component '{m.group(1)}' uses default export without named export",
                    }
                )

        is_unit_test = bool(re.search(r"(?:\.test|\.spec)\.(?:ts|tsx)$", rel)) and "/e2e/" not in f"/{rel}"
        if is_unit_test:
            for idx, line in enumerate(lines, 1):
                if FIRE_EVENT_RE.search(line):
                    findings.append(
                        {
                            "file": rel,
                            "line": idx,
                            "rule": "user-over-fireevents",
                            "message": "Prefer @testing-library/user-event over fireEvent (ui-development/test-best-practices)",
                        }
                    )
                if RAW_HTTP_MOCK_RE.search(line):
                    findings.append(
                        {
                            "file": rel,
                            "line": idx,
                            "rule": "prefer-msw-over-mock",
                            "message": "Prefer MSW handlers over mocking fetch/axios directly (ui-development/test-best-practices)",
                        }
                    )
    return findings


def _parse_json_items(raw: str, keys: tuple[str, ...]) -> list[Any]:
    text = raw.strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return [line for line in text.splitlines() if line.strip()]
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        for key in keys:
            val = parsed.get(key)
            if isinstance(val, list):
                return val
    return []


def _extract_target_id(list_pages_output: str) -> str:
    items = _parse_json_items(list_pages_output, ("pages", "targets"))
    for item in items:
        if isinstance(item, dict):
            for key in ("target", "targetId", "id", "word_id", "name"):
                val = item.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        elif isinstance(item, str):
            m = re.search(r"\b([a-z]+-[a-z]+)\b", item)
            if m:
                return m.group(1)
    return ""


def _slugify_route(route: str) -> str:
    cleaned = route.strip("/").replace("/", "_") or "home"
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", cleaned)[:60]


def run_aeroxy_browser_gate(
    *,
    routes: list[str],
    base_url: str,
    screenshot_dir: Path,
    wait_for: str | None = None,
    viewports: list[str] | None = None,
    allow_statuses: set[int] | None = None,
    auth_redirect_template: str | None = None,
    run_perf: bool = False,
    mcp_repo: Path | None = None,
) -> dict[str, Any]:
    """Run unattended headless Chrome verification across routes and viewports."""
    if not Path(AEROXY_CDT_BIN).exists():
        raise RuntimeError(f"Aeroxy chrome-devtools CLI not found at {AEROXY_CDT_BIN}")
    if not Path(CHROME_APP_BIN).exists():
        raise RuntimeError(f"Google Chrome binary not found at {CHROME_APP_BIN}")

    active_viewports = viewports or ["1440x900", "390x844"]
    allowed = allow_statuses or set()
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    user_data_dir = Path(f"/tmp/harness-cdp-{os.getpid()}")
    shutil.rmtree(user_data_dir, ignore_errors=True)
    user_data_dir.mkdir(parents=True, exist_ok=True)
    cdp_env = {"CHROME_USER_DATA_DIR": str(user_data_dir)}

    run_cmd([AEROXY_CDT_BIN, "kill-daemon", "--force"], timeout=10, extra_env=cdp_env)
    chrome_proc = subprocess.Popen(
        [
            CHROME_APP_BIN,
            "--headless=new",
            "--remote-debugging-port=0",
            f"--user-data-dir={user_data_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    results: list[dict[str, Any]] = []
    console_errors: list[dict[str, Any]] = []
    network_failures: list[dict[str, Any]] = []
    perf_summary: dict[str, Any] | None = None

    try:
        active_port = user_data_dir / "DevToolsActivePort"
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not active_port.is_file():
            time.sleep(0.25)
        if not active_port.is_file():
            raise RuntimeError("Headless Chrome failed to expose DevToolsActivePort")

        pages_res = run_cmd([AEROXY_CDT_BIN, "list-pages", "--json"], timeout=15, extra_env=cdp_env)
        target = _extract_target_id(pages_res.stdout)
        if not target:
            pages_plain = run_cmd([AEROXY_CDT_BIN, "list-pages"], timeout=15, extra_env=cdp_env)
            target = _extract_target_id(pages_plain.stdout)
        if not target:
            raise RuntimeError(f"Could not determine browser target ID from list-pages: {pages_res.stdout}")

        for route in routes:
            normalized_route = route if route.startswith("/") else f"/{route}"
            if auth_redirect_template:
                target_url = auth_redirect_template.format(
                    base_url=base_url.rstrip("/"),
                    redirect_to=urllib.parse.quote(normalized_route, safe="/?=&"),
                )
            else:
                target_url = f"{base_url.rstrip('/')}{normalized_route}"

            for vp in active_viewports:
                nav_res = run_cmd(
                    [AEROXY_CDT_BIN, "--target", target, "navigate", target_url, "--viewport", vp],
                    timeout=30,
                    extra_env=cdp_env,
                )
                if nav_res.returncode != 0:
                    raise RuntimeError(f"Navigate failed for {target_url} ({vp}): {nav_res.stderr or nav_res.stdout}")

                if wait_for:
                    wait_res = run_cmd(
                        [AEROXY_CDT_BIN, "--target", target, "wait-for", wait_for, "--timeout", "8000"],
                        timeout=15,
                        extra_env=cdp_env,
                    )
                    if wait_res.returncode != 0:
                        console_errors.append(
                            {
                                "route": normalized_route,
                                "viewport": vp,
                                "message": f"wait-for '{wait_for}' timed out",
                            }
                        )
                else:
                    time.sleep(1.2)

                shot_path = screenshot_dir / f"{_slugify_route(normalized_route)}_{vp}.png"
                run_cmd(
                    [AEROXY_CDT_BIN, "--target", target, "screenshot", "-o", str(shot_path)],
                    timeout=20,
                    extra_env=cdp_env,
                )

                con_res = run_cmd(
                    [AEROXY_CDT_BIN, "--target", target, "console", "--type", "error", "--json"],
                    timeout=15,
                    extra_env=cdp_env,
                )
                for item in _parse_json_items(con_res.stdout, ("messages", "entries", "items")):
                    msg_text = item.get("text") or item.get("message") or str(item) if isinstance(item, dict) else str(item)
                    if msg_text.strip():
                        console_errors.append({"route": normalized_route, "viewport": vp, "message": msg_text.strip()})

                net_res = run_cmd(
                    [AEROXY_CDT_BIN, "--target", target, "network", "--type", "Fetch", "--type", "XHR", "--json"],
                    timeout=15,
                    extra_env=cdp_env,
                )
                for item in _parse_json_items(net_res.stdout, ("requests", "entries", "items")):
                    if not isinstance(item, dict):
                        continue
                    status = item.get("status") or item.get("statusCode") or item.get("responseStatus") or 0
                    failed = bool(item.get("failed") or item.get("errorText"))
                    try:
                        status_int = int(status)
                    except (TypeError, ValueError):
                        status_int = 0
                    if failed or (status_int >= 400 and status_int not in allowed):
                        network_failures.append(
                            {
                                "route": normalized_route,
                                "viewport": vp,
                                "url": item.get("url") or "",
                                "status": status_int,
                                "error": item.get("errorText") or "",
                            }
                        )

                results.append(
                    {
                        "route": normalized_route,
                        "url": target_url,
                        "viewport": vp,
                        "screenshot": str(shot_path) if shot_path.is_file() else "",
                    }
                )

        if run_perf and mcp_repo:
            mcp_bin = mcp_repo / "node_modules" / ".bin" / "chrome-devtools"
            if mcp_bin.is_file():
                first_route = routes[0] if routes[0].startswith("/") else f"/{routes[0]}"
                perf_url = f"{base_url.rstrip('/')}{first_route}"
                run_cmd([str(mcp_bin), "start", "--headless"], cwd=mcp_repo, timeout=30)
                try:
                    run_cmd([str(mcp_bin), "navigate_page", "1", "--type=url", f"--url={perf_url}"], cwd=mcp_repo, timeout=30)
                    run_cmd([str(mcp_bin), "emulate", "1", "--networkConditions=Fast 3G"], cwd=mcp_repo, timeout=15)
                    trace_res = run_cmd(
                        [
                            str(mcp_bin),
                            "performance_start_trace",
                            "1",
                            "--reload=true",
                            "--autoStop=true",
                            "--ignoreCache=true",
                        ],
                        cwd=mcp_repo,
                        timeout=60,
                    )
                    perf_summary = {
                        "url": perf_url,
                        "network": "Fast 3G",
                        "returncode": trace_res.returncode,
                        "output": trace_res.stdout.strip()[:2500],
                    }
                finally:
                    run_cmd([str(mcp_bin), "stop"], cwd=mcp_repo, timeout=15)
    finally:
        run_cmd([AEROXY_CDT_BIN, "kill-daemon", "--force"], timeout=10, extra_env=cdp_env)
        stop_process(chrome_proc.pid)
        shutil.rmtree(user_data_dir, ignore_errors=True)

    passed = not console_errors and not network_failures
    return {
        "passed": passed,
        "checks": results,
        "console_errors": console_errors,
        "network_failures": network_failures,
        "performance": perf_summary,
    }
