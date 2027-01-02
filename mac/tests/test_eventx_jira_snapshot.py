from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path

CONFIGS_REPO = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("eventx_jira_snapshot", str(CONFIGS_REPO / "mac/bin/eventx-jira-snapshot"))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = mod
loader.exec_module(mod)


class EventxJiraSnapshotTests(unittest.TestCase):
    def test_build_snapshot_classifies_statuses_and_skips_non_ready_labels(self) -> None:
        raw = [
            {"key": "EX-835", "fields": {"summary": "Fix logs", "status": {"name": "To Do"}, "priority": {"name": "Low"}, "labels": ["agent-ready", "backend"]}},
            {"key": "EX-839", "fields": {"summary": "Preview e2e", "status": {"name": "To Do"}, "priority": {"name": "Medium"}, "labels": ["agent-ready", "backend", "webapp"]}},
            {"key": "EX-703", "fields": {"summary": "Merged dupe", "status": {"name": "To Do"}, "priority": {"name": "Medium"}, "labels": ["agent-ready", "triage-merged"]}},
            {"key": "EX-590", "fields": {"summary": "Stopped", "status": {"name": "To Do"}, "priority": {"name": "High"}, "labels": ["agent-ready", "factory-stopped"]}},
            {"key": "EX-857", "fields": {"summary": "Active bug", "status": {"name": "In Progress"}, "priority": {"name": "Medium"}, "labels": ["backend"]}},
            {"key": "EX-900", "fields": {"summary": "Blocked", "status": {"name": "To Do"}, "priority": {"name": "Medium"}, "labels": ["agent-ready", "blocked"]}},
        ]
        snap = mod.build_snapshot(raw)
        self.assertEqual([i["id"] for i in snap["ready"]], ["EX-835", "EX-839"])
        self.assertEqual(snap["ready"][0]["subsystem"], "Backend")
        self.assertEqual(snap["ready"][0]["priority"], "Minor")
        self.assertEqual(snap["ready"][1]["subsystem"], "Full-Stack")
        self.assertEqual([i["id"] for i in snap["active"]], ["EX-857"])
        self.assertEqual([i["id"] for i in snap["blocked"]], ["EX-900"])
        self.assertEqual([i["id"] for i in snap["human_review"]], ["EX-590"])


if __name__ == "__main__":
    unittest.main()
