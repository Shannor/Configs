from __future__ import annotations

import argparse
import dataclasses
import importlib.machinery
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CONFIGS_REPO = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("pr_auto_review", str(CONFIGS_REPO / "mac/bin/pr-auto-review"))
spec = importlib.util.spec_from_loader(loader.name, loader)
auto_review = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = auto_review
loader.exec_module(auto_review)

CLEAN_REVIEW = {"overview": "No findings.", "recommended_verdict": "Approve", "inline_comments": []}
BLOCKING_REVIEW = {
    "overview": "The authorization check still needs to be restored.",
    "recommended_verdict": "Request changes",
    "inline_comments": [],
}


class AutoReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        state_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(auto_review, "STATE_DIR", state_dir))
        self.enterContext(patch.object(auto_review, "STATE_FILE", state_dir / "state.json"))
        self.enterContext(patch.object(auto_review, "log"))
        self.enterContext(patch.object(auto_review, "build_git_ssh_env"))
        self.enterContext(
            patch.object(auto_review, "prepare_worktree", side_effect=lambda pr, **kw: (state_dir, "base", pr.head_sha))
        )
        self.enterContext(patch.object(auto_review, "cleanup_worktree"))
        self.enterContext(patch.object(auto_review, "run_cmd"))
        self.enterContext(patch.object(auto_review, "collect_diff_hunk_lines", return_value={}))
        self.enterContext(patch.object(auto_review, "fetch_existing_comments_text", return_value="[Blocking] Missing auth"))
        self.enterContext(patch.object(auto_review, "fetch_linked_ticket_context", return_value="Ticket context"))
        self.model = self.enterContext(patch.object(auto_review, "run_agy_review", return_value=CLEAN_REVIEW))
        self.github = self.enterContext(patch.object(auto_review, "post_github_review", return_value=(0, 0)))
        self.bitbucket = self.enterContext(patch.object(auto_review, "post_bitbucket_review", return_value=(0, 0)))
        self.config = dict(auto_review.DEFAULT_CONFIG)
        self.pr = auto_review.PullRequest(
            repo=auto_review.RepoInfo("webapp", state_dir, "github", ""),
            pr_id="42",
            title="Update project",
            body="",
            author="dev",
            author_login="dev",
            source_branch="feature",
            dest_branch="main",
            head_sha="head-1",
            is_draft=False,
            updated_at="",
            url="",
        )

    def run_review(self, *, targeted: bool = False, dry_run: bool = False) -> int:
        args = argparse.Namespace(
            repo=self.pr.repo.name if targeted else None,
            pr=self.pr.pr_id if targeted else None,
            dry_run=dry_run,
        )
        with patch.object(auto_review, "collect_all_prs", return_value=[self.pr]):
            return auto_review.cmd_run(args, self.config, auto_review.load_state())

    def test_rotates_and_caps_scheduled_and_targeted_runs(self) -> None:
        self.config["max_reviews_per_pr"] = 10
        self.assertEqual(self.run_review(dry_run=True), 0)
        self.model.assert_not_called()
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.model.call_count, 1)

        self.pr = dataclasses.replace(self.pr, head_sha="head-2")
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.run_review(targeted=True), 0)
        self.pr = dataclasses.replace(self.pr, head_sha="head-3")
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.run_review(targeted=True), 0)
        self.assertEqual(self.model.call_count, 3)
        self.github.assert_not_called()

        prompts = [call.args[0] for call in self.model.call_args_list]
        self.assertIn("Correctness and safety", prompts[0])
        self.assertIn("Architecture and performance", prompts[1])
        self.assertIn("Fix verification and test coverage", prompts[2])
        self.assertIn("Last reviewed head: head-2", prompts[2])
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["review_count"], 3)
        self.assertEqual(entry["status"], "checked_no_findings")

    def test_model_failure_can_retry_but_publishing_failure_uses_slot(self) -> None:
        self.config["max_reviews_per_pr"] = 1
        self.model.side_effect = [RuntimeError("model failed"), BLOCKING_REVIEW]
        self.github.side_effect = RuntimeError("post failed")

        self.assertEqual(self.run_review(), 1)
        self.assertEqual(auto_review.load_state()["prs"], {})
        self.assertEqual(self.run_review(), 1)
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["review_count"], 1)
        self.assertEqual(entry["status"], "review_complete")

        self.assertEqual(self.run_review(targeted=True), 0)
        self.assertEqual(self.model.call_count, 2)
        self.github.assert_called_once()

    def test_legacy_reviewed_pr_continues_at_next_pass_on_bitbucket(self) -> None:
        self.pr = dataclasses.replace(self.pr, repo=dataclasses.replace(self.pr.repo, platform="bitbucket"))
        state = {"prs": {self.pr.state_key: {"head_sha": "old-head", "status": "reviewed"}}}
        auto_review.save_state(state)
        self.model.return_value = BLOCKING_REVIEW

        self.assertEqual(self.run_review(), 0)
        self.assertIn("Last reviewed head: old-head", self.model.call_args.args[0])
        self.bitbucket.assert_called_once_with(self.pr, BLOCKING_REVIEW, {}, "Architecture and performance")
        self.assertEqual(auto_review.load_state()["prs"][self.pr.state_key]["review_count"], 2)
