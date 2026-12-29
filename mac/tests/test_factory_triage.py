from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

CONFIGS_REPO = Path(__file__).resolve().parents[2]
ft_loader = importlib.machinery.SourceFileLoader("factory_triage", str(CONFIGS_REPO / "mac/bin/factory-triage"))
ft_spec = importlib.util.spec_from_loader(ft_loader.name, ft_loader)
ft = importlib.util.module_from_spec(ft_spec)
sys.modules[ft_loader.name] = ft
ft_loader.exec_module(ft)

sb_loader = importlib.machinery.SourceFileLoader("swiftbar_plugin", str(CONFIGS_REPO / "mac/swiftbar/pr-auto-review.15s.py"))
sb_spec = importlib.util.spec_from_loader(sb_loader.name, sb_loader)
sb = importlib.util.module_from_spec(sb_spec)
sys.modules[sb_loader.name] = sb
sb_loader.exec_module(sb)


def make_issue(
    issue_id: str,
    stage: str,
    *,
    summary: str = "summary",
    subsystem: str = "UI",
    priority: str = "Normal",
    tags: list[str] | None = None,
) -> dict:
    return {
        "idReadable": issue_id,
        "summary": summary,
        "tags": [{"name": t} for t in (tags or [])],
        "customFields": [
            {"name": "Stage", "value": {"name": stage}},
            {"name": "Subsystem", "value": {"name": subsystem}},
            {"name": "Priority", "value": {"name": priority}},
        ],
    }


class FactoryTriageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = json.loads(json.dumps(ft.DEFAULT_CONFIG))

    def test_compute_plan_promotes_unblocked_focus_backlog_and_tracks_blocked(self) -> None:
        issues = [
            make_issue("OT-162", "In Progress", priority="Critical", tags=["factory-focus"]),
            make_issue("OT-200", "Backlog", summary="Unblocked child"),
            make_issue("OT-201", "Backlog", summary="Blocked child"),
            make_issue("OT-202", "Ready", summary="Already ready", tags=["handoff:blocked"]),
            make_issue("OT-203", "Ready", summary="Waiting on human", tags=["handoff:human-review"]),
            make_issue("OT-204", "Backlog", summary="Outside focus"),
        ]
        subtasks = {"OT-162": ["OT-200", "OT-201", "OT-202", "OT-203"]}
        blockers = {"OT-201": ["OT-200"], "OT-202": []}

        plan = ft.compute_plan(issues, ["OT-162"], subtasks, blockers, self.config)

        self.assertEqual(plan["counts"]["active"], 1)
        self.assertEqual([p["id"] for p in plan["promotions"]], ["OT-200"])
        self.assertEqual([b["id"] for b in plan["blocked"]], ["OT-201"])
        self.assertEqual([h["id"] for h in plan["human_review"]], ["OT-203"])
        self.assertEqual([r["id"] for r in plan["ready"]], ["OT-200", "OT-202"])

        changes = {(c["id"], c["action"], c["tag"]) for c in plan["tag_changes"]}
        self.assertIn(("OT-200", "add", "handoff:agent-ready"), changes)
        self.assertIn(("OT-201", "add", "handoff:blocked"), changes)
        self.assertIn(("OT-202", "remove", "handoff:blocked"), changes)
        self.assertIn(("OT-202", "add", "handoff:agent-ready"), changes)
        self.assertNotIn(("OT-203", "add", "handoff:agent-ready"), changes)

    def test_find_new_human_reviews_diffs_against_previous_snapshot(self) -> None:
        previous = {"human_review": [{"id": "OT-172"}]}
        current = [{"id": "OT-172"}, {"id": "OT-173"}, {"id": "OT-174"}]
        new_items = ft.find_new_human_reviews(previous, current)
        self.assertEqual([r["id"] for r in new_items], ["OT-173", "OT-174"])
        self.assertEqual([r["id"] for r in ft.find_new_human_reviews(None, current)], ["OT-172", "OT-173", "OT-174"])

    def test_swiftbar_renders_factory_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            latest = Path(tmp) / "latest.json"
            lock = Path(tmp) / "run.lock"
            log_file = Path(tmp) / "launchd.log"
            log_file.write_text("ok\n", encoding="utf-8")
            latest.write_text(json.dumps({
                "updated_at": "2026-12-29T19:50:00+00:00",
                "trigger": "scheduled",
                "counts": {"active": 1, "ready": 2, "blocked": 1, "human_review": 0},
                "focus_epics": [{"id": "OT-162", "priority": "Critical", "summary": "Similarity", "url": "https://example/OT-162"}],
                "active": [{"id": "OT-162", "subsystem": "Full-Stack", "summary": "Similarity", "url": "https://example/OT-162"}],
                "ready": [{"id": "OT-171", "subsystem": "Backend", "summary": "Primary swap", "url": "https://example/OT-171"}],
                "blocked": [{"id": "OT-173", "subsystem": "UI", "summary": "Restore", "blockers": ["OT-172"], "url": "https://example/OT-173"}],
                "human_review": [],
                "errors": [],
            }), encoding="utf-8")

            buf = io.StringIO()
            with (
                patch.object(sb, "FACTORY_TRIAGE_LATEST_FILE", latest),
                patch.object(sb, "FACTORY_TRIAGE_LOCK_FILE", lock),
                patch.object(sb, "FACTORY_TRIAGE_LOG_FILE", log_file),
                redirect_stdout(buf),
            ):
                sb.render_factory_section(1798574000.0, "#888", "#fa0", "#f00")

            out = buf.getvalue()
            self.assertIn("Factory · YouTrack (OT)", out)
            self.assertIn("Active 1 · Ready 2 · Blocked 1 · Human 0", out)
            self.assertIn("OT-162 [Critical]", out)
            self.assertIn("OT-173 [UI] Restore (by OT-172)", out)
            self.assertIn("Run Factory Triage Now", out)


if __name__ == "__main__":
    unittest.main()
