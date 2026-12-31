from __future__ import annotations

import hashlib
import hmac
import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

CONFIGS_REPO = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("pr_webhook", str(CONFIGS_REPO / "mac/bin/pr-webhook"))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = mod
loader.exec_module(mod)


class PrWebhookTests(unittest.TestCase):
    def test_verify_github_signature(self) -> None:
        body = b'{"action":"opened"}'
        secret = "topsecret"
        good = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        self.assertTrue(mod.verify_github_signature(body, good, secret))
        self.assertFalse(mod.verify_github_signature(body, "sha256=bad", secret))
        self.assertFalse(mod.verify_github_signature(body, good, ""))

    def test_verify_bitbucket_signature(self) -> None:
        body = b'{"repository":{"name":"webapp"}}'
        secret = "bbsecret"
        good = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        self.assertTrue(mod.verify_bitbucket_signature(body, good, secret))
        self.assertFalse(mod.verify_bitbucket_signature(body, "sha256=wrong", secret))

    def test_dispatch_github_events_and_loop_guard(self) -> None:
        cmd = mod.dispatch_github_event(
            "pull_request",
            {"action": "opened", "repository": {"name": "OneTrick"}, "pull_request": {"number": 12, "draft": False}},
        )
        self.assertEqual(cmd[-4:], ["--repo", "oneTrick", "--pr", "12"])
        self.assertIsNone(
            mod.dispatch_github_event(
                "pull_request",
                {"action": "opened", "repository": {"name": "OneTrick"}, "pull_request": {"number": 12, "draft": True}},
            )
        )
        self.assertIsNone(
            mod.dispatch_github_event(
                "pull_request_review_comment",
                {
                    "action": "created",
                    "repository": {"name": "OneTrick"},
                    "pull_request": {"number": 12},
                    "comment": {"body": "Auto-fixed <!-- pr-auto-fix -->"},
                },
            )
        )

    def test_dispatch_bitbucket_events(self) -> None:
        cmd = mod.dispatch_bitbucket_event(
            "pullrequest:comment_created",
            {
                "repository": {"name": "webapp"},
                "pullrequest": {"id": 392},
                "comment": {"content": {"raw": "Please fix this"}},
            },
        )
        self.assertEqual(cmd[-4:], ["--repo", "webapp", "--pr", "392"])
        self.assertTrue(cmd[0].endswith("pr-auto-fix"))

    def test_dispatch_merge_events_trigger_cleanup(self) -> None:
        gh_cmd = mod.dispatch_github_event(
            "pull_request",
            {
                "action": "closed",
                "repository": {"name": "OneTrickUI"},
                "pull_request": {"number": 165, "merged": True, "head": {"ref": "fix/ot-206-mobile-loadout-tabs"}},
            },
        )
        self.assertEqual(
            gh_cmd[-8:],
            [
                "--cleanup-repo", "oneTrickUI",
                "--cleanup-branch", "fix/ot-206-mobile-loadout-tabs",
                "--cleanup-pr", "165",
                "--cleanup-media-repo", "OneTrickUI",
            ],
        )
        self.assertIsNone(
            mod.dispatch_github_event(
                "pull_request",
                {
                    "action": "closed",
                    "repository": {"name": "OneTrickUI"},
                    "pull_request": {"number": 165, "merged": False, "head": {"ref": "fix/ot-206"}},
                },
            )
        )
        bb_cmd = mod.dispatch_bitbucket_event(
            "pullrequest:fulfilled",
            {
                "repository": {"name": "webapp"},
                "pullrequest": {"id": 392, "source": {"branch": {"name": "fix/ex-640"}}},
            },
        )
        self.assertEqual(bb_cmd[-6:], ["--cleanup-repo", "webapp", "--cleanup-branch", "fix/ex-640", "--cleanup-pr", "392"])

    def test_issue_comment_from_human_resumes_held_github_pr(self) -> None:
        with patch.object(mod, "maybe_resume_held_github_pr", return_value=True) as resume_mock:
            cmd = mod.dispatch_github_event(
                "issue_comment",
                {
                    "action": "created",
                    "repository": {"name": "OneTrick"},
                    "issue": {"number": 182, "pull_request": {"url": "https://api.github.com/repos/Shannor/OneTrick/pulls/182"}},
                    "comment": {"user": {"login": "Shannor"}, "body": "Proceed without read scope."},
                },
            )
        resume_mock.assert_called_once_with("oneTrick", "182", "Shannor", "Proceed without read scope.")
        self.assertEqual(cmd[-4:], ["--repo", "oneTrick", "--pr", "182"])
        self.assertTrue(cmd[0].endswith("pr-auto-fix"))

        # Plain GitHub issues (not PRs) are ignored.
        with patch.object(mod, "maybe_resume_held_github_pr") as resume_mock:
            self.assertIsNone(
                mod.dispatch_github_event(
                    "issue_comment",
                    {
                        "action": "created",
                        "repository": {"name": "OneTrick"},
                        "issue": {"number": 9},
                        "comment": {"user": {"login": "Shannor"}, "body": "note"},
                    },
                )
            )
        resume_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
