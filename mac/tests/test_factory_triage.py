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


WELL_SPECIFIED_UI_DESC = """## Outcome
- Add owner-only route `/profile/:id/c/:characterId/loadouts/merged` behind `ENABLE_MERGED_BUILD_REVIEW`.
- Show a `Merged Builds (N)` button in the Loadouts header when `mergedGroupCount > 0`.

## Out of scope
- Restore and Make Primary buttons (follow-up slice).

## End-to-end check
Run Vitest + React Testing Library + MSW tests and verify in headless Chrome via `onetrick-harness browser`.

## User journey
1. Owner opens `/profile/:id/c/:characterId/loadouts`.
2. Owner clicks `Merged Builds (N)` to inspect merged groups.
"""


def make_issue(
    issue_id: str,
    stage: str,
    *,
    summary: str = "summary",
    description: str = WELL_SPECIFIED_UI_DESC,
    subsystem: str = "UI",
    priority: str = "Normal",
    tags: list[str] | None = None,
) -> dict:
    return {
        "idReadable": issue_id,
        "summary": summary,
        "description": description,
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
            make_issue("OT-201", "Backlog", summary="Child with unfinished dependencies", tags=["handoff:blocked"]),
            make_issue("OT-202", "Ready", summary="Already ready", tags=["handoff:blocked"]),
            make_issue("OT-203", "Ready", summary="Waiting on human", tags=["handoff:human-review"]),
            make_issue("OT-204", "Backlog", summary="Outside focus"),
            make_issue("OT-205", "In Progress", summary="Blocked active work"),
            make_issue("OT-206", "Ready", summary="Blocked ready work", tags=["handoff:agent-ready"]),
            make_issue("OT-207", "Done", summary="Finished work", tags=["handoff:human-review"]),
        ]
        subtasks = {"OT-162": ["OT-200", "OT-201", "OT-202", "OT-203"]}
        blockers = {"OT-201": ["OT-200"], "OT-202": ["OT-207"], "OT-205": ["OT-200"], "OT-206": ["OT-200"]}

        plan = ft.compute_plan(issues, ["OT-162"], subtasks, blockers, self.config)

        self.assertEqual(plan["counts"]["active"], 1)
        self.assertEqual([p["id"] for p in plan["promotions"]], ["OT-200"])
        self.assertEqual([b["id"] for b in plan["blocked"]], ["OT-205", "OT-206"])
        self.assertEqual([h["id"] for h in plan["human_review"]], ["OT-203"])
        self.assertEqual([r["id"] for r in plan["ready"]], ["OT-200", "OT-202"])

        changes = {(c["id"], c["action"], c["tag"]) for c in plan["tag_changes"]}
        self.assertIn(("OT-200", "add", "handoff:agent-ready"), changes)
        self.assertIn(("OT-201", "remove", "handoff:blocked"), changes)
        self.assertNotIn(("OT-201", "add", "handoff:blocked"), changes)
        self.assertIn(("OT-205", "add", "handoff:blocked"), changes)
        self.assertIn(("OT-206", "remove", "handoff:agent-ready"), changes)
        self.assertIn(("OT-202", "remove", "handoff:blocked"), changes)
        self.assertIn(("OT-202", "add", "handoff:agent-ready"), changes)
        self.assertNotIn(("OT-203", "add", "handoff:agent-ready"), changes)

    def test_readiness_gate_tags_thin_tickets_needs_more_detail(self) -> None:
        issues = [
            make_issue("OT-300", "Ready", summary="Detailed UI ticket", description=WELL_SPECIFIED_UI_DESC, tags=["needs-more-detail"]),
            make_issue("OT-301", "Ready", summary="Too thin", description="Fix the bug.", tags=["handoff:agent-ready"]),
            make_issue(
                "OT-302",
                "Ready",
                summary="UI missing journey",
                description="## Outcome\n- Update `app/routes/loadout.tsx` layout.\n## End-to-end check\nRun Vitest.",
                subsystem="UI",
            ),
            make_issue(
                "OT-303",
                "Ready",
                summary="Full-Stack needs splitting",
                description=WELL_SPECIFIED_UI_DESC,
                subsystem="Full-Stack",
            ),
        ]
        plan = ft.compute_plan(issues, [], {}, {}, self.config)

        self.assertEqual([r["id"] for r in plan["ready"]], ["OT-300"])
        self.assertEqual([n["id"] for n in plan["needs_detail"]], ["OT-301", "OT-302", "OT-303"])
        ot303 = next(n for n in plan["needs_detail"] if n["id"] == "OT-303")
        self.assertTrue(any("Full-Stack" in m for m in ot303["readiness"]["missing"]))

        changes = {(c["id"], c["action"], c["tag"]) for c in plan["tag_changes"]}
        self.assertIn(("OT-300", "add", "handoff:agent-ready"), changes)
        self.assertIn(("OT-300", "remove", "needs-more-detail"), changes)
        self.assertIn(("OT-301", "add", "needs-more-detail"), changes)
        self.assertIn(("OT-301", "remove", "handoff:agent-ready"), changes)
        self.assertIn(("OT-302", "add", "needs-more-detail"), changes)
        ot302 = next(n for n in plan["needs_detail"] if n["id"] == "OT-302")
        self.assertIn("UI ticket missing ## User journey", ot302["readiness"]["missing"])

    def test_fetch_unresolved_issues_supports_multiple_projects(self) -> None:
        cfg = dict(self.config, projects=["OT", "13T"])
        self.assertEqual(ft.configured_projects(cfg), ["OT", "13T"])
        self.assertEqual(ft.configured_projects(self.config), ["OT"])

        responses = [
            type("Res", (), {"returncode": 0, "stdout": json.dumps([make_issue("OT-1", "Ready")]), "stderr": ""})(),
            type("Res", (), {"returncode": 0, "stdout": json.dumps([make_issue("13T-1", "Ready", subsystem="Landing")]), "stderr": ""})(),
        ]
        with patch.object(ft, "run_yt", side_effect=responses) as mock_yt:
            issues = ft.fetch_unresolved_issues(cfg)

        self.assertEqual([i["idReadable"] for i in issues], ["OT-1", "13T-1"])
        self.assertEqual(mock_yt.call_count, 2)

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
                "counts": {"active": 1, "ready": 2, "blocked": 2, "human_review": 0},
                "focus_epics": [{"id": "OT-162", "priority": "Critical", "summary": "Similarity", "url": "https://example/OT-162"}],
                "active": [{"id": "OT-162", "subsystem": "Full-Stack", "summary": "Similarity", "url": "https://example/OT-162"}],
                "ready": [{"id": "OT-171", "subsystem": "Backend", "summary": "Primary swap", "url": "https://example/OT-171"}],
                "blocked": [
                    {"id": "OT-173", "stage": "In Progress", "blockers": ["OT-172"]},
                    {"id": "OT-174", "stage": "Backlog", "blockers": ["OT-173"]},
                ],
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
                sb.render_factory_section(sb.load_factory_triage_latest(), 1798574000.0, "#888", "#f00")

            out = buf.getvalue()
            self.assertIn("Factory · YouTrack (OT)", out)
            self.assertIn("Active 1 · Ready 2 · Blocked 1 · Human 0", out)
            self.assertIn("Open Factory Desk", out)
            self.assertIn(str(sb.FACTORY_DASHBOARD), out)
            self.assertNotIn("OT-173", out)
            self.assertIn("Run Factory Triage Now", out)


if __name__ == "__main__":
    unittest.main()
