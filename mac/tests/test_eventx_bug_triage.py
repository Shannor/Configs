from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path

CONFIGS_REPO = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("eventx_bug_triage", str(CONFIGS_REPO / "mac/bin/eventx-bug-triage"))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = mod
loader.exec_module(mod)


class EventXBugTriageTests(unittest.TestCase):
    def test_guardrails_override_risky_agent_ready(self) -> None:
        base = {
            "verdict": "pass",
            "decision": "agent_ready",
            "risk": "low",
            "business_implication": False,
            "complexity": "low",
            "repos": ["backend"],
            "ui": False,
            "root_cause": "Unwrapped DB error returned to caller.",
            "proposed_fix": "Return generic error message and log details.",
            "target_files": ["api/apiv2_sources.go"],
            "verification": "go test ./api/...",
            "risks": [],
            "summary": "Isolated error message change.",
        }
        self.assertEqual(mod.enforce_decision_guardrails(base)["decision"], "agent_ready")

        biz = dict(base, business_implication=True)
        out = mod.enforce_decision_guardrails(biz)
        self.assertEqual(out["decision"], "needs_human_review")
        self.assertEqual(out["verdict"], "needs-human")
        self.assertEqual(out["risk"], "high")

        high = dict(base, risk="high")
        out = mod.enforce_decision_guardrails(high)
        self.assertEqual(out["decision"], "needs_human_review")
        self.assertEqual(out["verdict"], "needs-human")

        no_files = dict(base, target_files=[])
        out = mod.enforce_decision_guardrails(no_files)
        self.assertEqual(out["decision"], "needs_more_detail")
        self.assertEqual(out["verdict"], "blocked")

    def test_format_jira_comment_matches_eventx_factory_headers(self) -> None:
        comment = mod.format_jira_comment({
            "verdict": "pass",
            "decision": "agent_ready",
            "risk": "low",
            "business_implication": False,
            "complexity": "low",
            "repos": ["backend"],
            "ui": False,
            "root_cause": "Raw DB error echoed.",
            "proposed_fix": "Map to safe message.",
            "target_files": ["api/apiv2_sources.go"],
            "verification": "go test ./api/...",
            "risks": ["Check caller expectations"],
            "summary": "Clean one-file fix.",
        })
        self.assertTrue(comment.startswith("verdict: pass\nsummary: Clean one-file fix.\nrisk: low\ncomplexity: low\nrepos: backend\nui: false"))
        self.assertIn("api/apiv2_sources.go", comment)
        self.assertIn("verification: go test ./api/...", comment)


if __name__ == "__main__":
    unittest.main()
