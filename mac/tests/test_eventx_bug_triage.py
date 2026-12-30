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
            "decision": "agent_ready",
            "business_implication": False,
            "complexity": "small",
            "repo": "backend",
            "root_cause": "Unwrapped DB error returned to caller.",
            "proposed_fix": "Return generic error message and log details.",
            "target_files": ["internal/handlers/opendate.go"],
            "verification": "go test ./internal/handlers/...",
            "risks": [],
            "reason": "Isolated error message change.",
        }
        self.assertEqual(mod.enforce_decision_guardrails(base)["decision"], "agent_ready")

        biz = dict(base, business_implication=True)
        out = mod.enforce_decision_guardrails(biz)
        self.assertEqual(out["decision"], "needs_human_review")
        self.assertIn("business implication", out["reason"])

        large = dict(base, complexity="large")
        out = mod.enforce_decision_guardrails(large)
        self.assertEqual(out["decision"], "needs_human_review")
        self.assertIn("large complexity", out["reason"])

        no_files = dict(base, target_files=[])
        out = mod.enforce_decision_guardrails(no_files)
        self.assertEqual(out["decision"], "needs_more_detail")
        self.assertIn("no target files", out["reason"])

    def test_format_jira_comment_includes_key_sections(self) -> None:
        comment = mod.format_jira_comment({
            "decision": "agent_ready",
            "business_implication": False,
            "complexity": "small",
            "repo": "backend",
            "root_cause": "Raw DB error echoed.",
            "proposed_fix": "Map to safe message.",
            "target_files": ["internal/handlers/opendate.go"],
            "verification": "go test ./internal/handlers/...",
            "risks": ["Check caller expectations"],
            "reason": "Clean one-file fix.",
        })
        self.assertIn("Agent Ready", comment)
        self.assertIn("internal/handlers/opendate.go", comment)
        self.assertIn("Verification: go test ./internal/handlers/...", comment)
        self.assertIn("Check caller expectations", comment)


if __name__ == "__main__":
    unittest.main()
