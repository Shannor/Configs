from __future__ import annotations

import argparse
import dataclasses
import importlib.machinery
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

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
        self.enterContext(patch.object(auto_review, "BITBUCKET_CREDENTIALS_FILE", state_dir / "credentials.toml"))
        self.log = self.enterContext(patch.object(auto_review, "log"))
        self.enterContext(patch.object(auto_review, "build_git_ssh_env"))
        self.enterContext(
            patch.object(auto_review, "prepare_worktree", side_effect=lambda pr, **kw: (state_dir, "base", pr.head_sha))
        )
        self.enterContext(patch.object(auto_review, "cleanup_worktree"))
        self.command = self.enterContext(
            patch.object(auto_review, "run_cmd", return_value=subprocess.CompletedProcess([], 0, "", ""))
        )
        self.enterContext(patch.object(auto_review, "collect_diff_hunk_lines", return_value={}))
        self.enterContext(patch.object(auto_review, "fetch_existing_comments_text", return_value="[Blocking] Missing auth"))
        self.enterContext(patch.object(auto_review, "fetch_linked_ticket_context", return_value="Ticket context"))
        self.run_agy_review = auto_review.run_agy_review
        self.model = self.enterContext(patch.object(auto_review, "run_agy_review", return_value=CLEAN_REVIEW))
        self.codex = self.enterContext(patch.object(auto_review, "run_codex_review", return_value=CLEAN_REVIEW))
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

    def run_review(self, *, targeted: bool = False, dry_run: bool = False, reviewer: str = "agy") -> int:
        args = argparse.Namespace(
            repo=self.pr.repo.name if targeted else None,
            pr=self.pr.pr_id if targeted else None,
            dry_run=dry_run,
            reviewer=reviewer,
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
        self.assertEqual(self.model.call_count, 1)
        self.assertEqual(self.run_review(targeted=True), 0)
        self.pr = dataclasses.replace(self.pr, head_sha="head-3")
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.run_review(targeted=True), 0)
        self.assertEqual(self.model.call_count, 3)
        self.github.assert_not_called()

        prompts = [call.args[0] for call in self.model.call_args_list]
        self.assertIn("Correctness and safety", prompts[0])
        self.assertIn("Architecture and performance", prompts[1])
        self.assertIn("git diff head-1..HEAD", prompts[1])
        self.assertIn("Fix verification and test coverage", prompts[2])
        self.assertIn("Last reviewed head: head-2", prompts[2])
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["review_count"], 3)
        self.assertEqual(entry["status"], "reviewed")
        self.assertEqual(entry["verdict"], "Approve")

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

        self.assertEqual(self.run_review(targeted=True), 0)
        self.assertIn("Last reviewed head: old-head", self.model.call_args.args[0])
        self.bitbucket.assert_called_once_with(self.pr, BLOCKING_REVIEW, {}, "Architecture and performance", "agy")
        self.assertEqual(auto_review.load_state()["prs"][self.pr.state_key]["review_count"], 2)

    def test_quota_cooldown_stops_batch_and_persists_for_next_process(self) -> None:
        next_pr = dataclasses.replace(self.pr, pr_id="43")
        quota_event = {"event": "result", "result": {
            "status": "ERROR",
            "error": {"error_code": 429, "message": "Resets in 1m21s."},
        }}

        def quota_failure(prompt, worktree, timeout, metrics):
            self.command.return_value = subprocess.CompletedProcess([], 3, json.dumps(quota_event), "")
            return self.run_agy_review(prompt, worktree, timeout, metrics)

        self.model.side_effect = quota_failure
        with (
            patch.object(auto_review, "collect_all_prs", return_value=[self.pr, next_pr]) as collect,
            patch.object(auto_review.time, "time", return_value=1000) as clock,
        ):
            args = argparse.Namespace(repo=None, pr=None, dry_run=False, reviewer="agy")
            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 1)
            self.model.assert_called_once()
            state = auto_review.load_state()
            self.assertEqual(state["quota_resume_at"], 1081)
            self.assertEqual(state["prs"], {})

            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 0)
            collect.assert_called_once()
            self.model.assert_called_once()
            clock.return_value = 1082
            self.model.side_effect = None
            self.command.return_value = subprocess.CompletedProcess([], 0, "", "")
            self.assertEqual(self.run_review(), 0)
            self.assertEqual(self.model.call_count, 2)

    def test_metrics_include_final_usage_when_publishing_fails(self) -> None:
        events = [
            {"event": "step_update", "step_update": {"usage": {"input_tokens": 10, "total_tokens": 15}}},
            {"event": "result", "result": {
                "status": "SUCCESS",
                "structured_output": BLOCKING_REVIEW,
                "usage": {"input_tokens": 70, "output_tokens": 30, "total_tokens": 100},
            }},
        ]

        def run_review_model(prompt, worktree, timeout, metrics):
            self.command.return_value = subprocess.CompletedProcess(
                [], 0, "\n".join(json.dumps(event) for event in events), ""
            )
            return self.run_agy_review(prompt, worktree, timeout, metrics)

        self.model.side_effect = run_review_model
        self.github.side_effect = RuntimeError("post failed")
        self.assertEqual(self.run_review(), 1)
        metrics_log = self.log.call_args.args[0]
        self.assertIn("outcome=failed", metrics_log)
        self.assertIn("elapsed_seconds=", metrics_log)
        self.assertIn("model_seconds=", metrics_log)
        self.assertIn("input_tokens=70", metrics_log)
        self.assertIn("output_tokens=30", metrics_log)
        self.assertIn("total_tokens=100", metrics_log)
        self.assertIn("thinking_tokens=unavailable", metrics_log)

    def test_targeted_codex_review_keeps_its_own_quota_and_labels_its_findings(self) -> None:
        auto_review.save_state({"prs": {}, "quota_resume_at": 9999999999})
        self.codex.return_value = BLOCKING_REVIEW
        self.assertEqual(self.run_review(targeted=True, reviewer="codex"), 0)
        self.model.assert_not_called()
        self.github.assert_called_once_with(self.pr, self.pr.head_sha, BLOCKING_REVIEW, {}, "Correctness and safety", "codex")
        self.assertEqual(auto_review.load_state()["prs"][self.pr.state_key]["review_count"], 1)

    def test_scheduled_run_defaults_to_ensemble(self) -> None:
        with patch.object(sys, "argv", ["pr-auto-review"]):
            args = auto_review.parse_args()
        with patch.object(auto_review, "collect_all_prs", return_value=[self.pr]):
            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 0)
        self.codex.assert_called_once()
        self.model.assert_called_once()
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["reviewer"], "ensemble")
        self.assertEqual(entry["reviewers"], ["codex", "agy"])
        self.assertNotIn("pending_reviewers", entry)

    def test_comparison_uses_same_prompt_without_posting_or_advancing_state(self) -> None:
        report = self.pr.repo.path / "comparison.json"
        self.pr = dataclasses.replace(self.pr, head_sha="b" * 40)
        state = {"prs": {self.pr.state_key: {"review_count": 3}}}
        with patch.object(auto_review, "prepare_worktree", return_value=(self.pr.repo.path, "a" * 40, self.pr.head_sha)):
            self.assertEqual(auto_review.compare_reviewers(self.pr, self.config, state, report, self.pr.head_sha), 0)
        self.assertEqual(self.codex.call_args.args[0], self.model.call_args.args[0])
        self.assertTrue(self.model.call_args.kwargs["sandbox"])
        self.assertEqual(json.loads(report.read_text())["head_sha"], self.pr.head_sha)
        self.assertEqual(state["prs"][self.pr.state_key]["review_count"], 3)
        self.assertEqual(auto_review.load_state()["prs"], {})
        self.github.assert_not_called()
        self.bitbucket.assert_not_called()

    def test_codex_usage_counts_cached_and_reasoning_as_subsets(self) -> None:
        events = [
            {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(CLEAN_REVIEW)}},
            {"type": "turn.completed", "usage": {
                "input_tokens": 100, "cached_input_tokens": 75, "output_tokens": 20, "reasoning_output_tokens": 8,
            }},
        ]
        metrics = auto_review.ReviewMetrics()
        message, error = auto_review.read_codex_events("\n".join(json.dumps(event) for event in events), metrics)
        self.assertEqual(json.loads(message), CLEAN_REVIEW)
        self.assertEqual(error, "")
        self.assertEqual(metrics.usage, {
            "input_tokens": 100, "cache_read_tokens": 75, "output_tokens": 20, "thinking_tokens": 8, "total_tokens": 120,
        })

    def command_calls(self) -> list[list[str]]:
        return [call.args[0] for call in self.command.call_args_list if call.args]

    def test_clean_github_review_approves_and_comments(self) -> None:
        self.assertEqual(self.run_review(), 0)
        approvals = [cmd for cmd in self.command_calls() if cmd[:3] == ["gh", "pr", "review"] and "--approve" in cmd]
        self.assertEqual(len(approvals), 1)
        body = next(
            call.kwargs["input_text"]
            for call in self.command.call_args_list
            if call.args and call.args[0][:3] == ["gh", "pr", "review"] and "--approve" in call.args[0]
        )
        self.assertIn("Approved. LGTM", body)
        self.github.assert_not_called()
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["status"], "reviewed")
        self.assertEqual(entry["inline_count"], 0)

    def test_clean_bitbucket_review_approves_and_comments(self) -> None:
        self.pr = dataclasses.replace(self.pr, repo=dataclasses.replace(self.pr.repo, platform="bitbucket"))
        self.assertEqual(self.run_review(), 0)
        commands = self.command_calls()
        comments = [cmd for cmd in commands if cmd[:4] == ["bb", "pullrequest", "comment", "create"]]
        approvals = [cmd for cmd in commands if cmd[:3] == ["bb", "pullrequest", "approve"]]
        self.assertEqual(len(comments), 1)
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0][3], self.pr.pr_id)
        self.assertIn("Approved. LGTM", comments[0][comments[0].index("--comment") + 1])
        self.bitbucket.assert_not_called()

    def test_github_self_approval_falls_back_to_lgtm_comment(self) -> None:
        def run(args, **kwargs):
            if args[:3] == ["gh", "pr", "review"] and "--approve" in args:
                return subprocess.CompletedProcess(args, 1, "", "Can not approve your own pull request")
            return subprocess.CompletedProcess(args, 0, "", "")

        self.command.side_effect = run
        self.assertEqual(self.run_review(), 0)
        review_calls = [cmd for cmd in self.command_calls() if cmd[:3] == ["gh", "pr", "review"]]
        self.assertEqual(review_calls[0][4], "--approve")
        self.assertEqual(review_calls[1][4], "--comment")
        self.assertIn("outcome=approved", self.log.call_args.args[0])
        self.assertTrue(any("rejected self-approval" in call.args[0] for call in self.log.call_args_list))

    def test_findings_are_not_approved(self) -> None:
        self.model.return_value = BLOCKING_REVIEW
        self.assertEqual(self.run_review(), 0)
        self.assertFalse(any("--approve" in cmd or cmd[:3] == ["bb", "pullrequest", "approve"] for cmd in self.command_calls()))
        self.github.assert_called_once()

    def test_comment_only_without_inline_comments_is_not_approved(self) -> None:
        self.model.return_value = {
            "overview": "A nonblocking note.",
            "recommended_verdict": "Comment only",
            "inline_comments": [],
        }
        self.assertEqual(self.run_review(), 0)
        self.assertFalse(any(cmd[:3] == ["gh", "pr", "review"] for cmd in self.command_calls()))
        self.assertEqual(auto_review.load_state()["prs"][self.pr.state_key]["status"], "checked_no_findings")

    def test_github_ci_gates_pending_and_failed_but_allows_passed_with_skipped(self) -> None:
        def set_checks(rc: int, payload: list[dict[str, str]]) -> None:
            def run(args, **kwargs):
                if args[:3] == ["gh", "pr", "checks"]:
                    return subprocess.CompletedProcess(args, rc, json.dumps(payload), "")
                return subprocess.CompletedProcess(args, 0, "", "")

            self.command.side_effect = run

        set_checks(8, [{"bucket": "pending", "name": "test", "state": "IN_PROGRESS", "workflow": "CI"}])
        self.assertEqual(self.run_review(), 0)
        self.model.assert_not_called()
        self.assertEqual(auto_review.load_state()["prs"], {})
        self.assertTrue(any("ci-pending" in call.args[0] for call in self.log.call_args_list))

        set_checks(1, [
            {"bucket": "pass", "name": "lint", "state": "SUCCESS", "workflow": "CI"},
            {"bucket": "fail", "name": "test", "state": "FAILURE", "workflow": "CI"},
        ])
        self.assertEqual(self.run_review(), 0)
        self.model.assert_not_called()
        self.assertTrue(any("ci-failed" in call.args[0] for call in self.log.call_args_list))

        set_checks(0, [
            {"bucket": "pass", "name": "test", "state": "SUCCESS", "workflow": "CI"},
            {"bucket": "skipping", "name": "Request preview", "state": "SKIPPED", "workflow": "Preview"},
        ])
        self.assertEqual(self.run_review(), 0)
        self.model.assert_called_once()

    def test_github_ci_allows_no_checks_or_skipped_only_and_blocks_on_lookup_error(self) -> None:
        self.command.side_effect = lambda args, **kw: (
            subprocess.CompletedProcess(args, 1, "", "API timeout")
            if args[:3] == ["gh", "pr", "checks"]
            else subprocess.CompletedProcess(args, 0, "", "")
        )
        self.assertEqual(self.run_review(), 0)
        self.model.assert_not_called()

        self.command.side_effect = lambda args, **kw: (
            subprocess.CompletedProcess(args, 1, "", "no checks reported on the 'feature' branch")
            if args[:3] == ["gh", "pr", "checks"]
            else subprocess.CompletedProcess(args, 0, "", "")
        )
        self.assertEqual(self.run_review(), 0)
        self.model.assert_called_once()

        self.command.side_effect = lambda args, **kw: (
            subprocess.CompletedProcess(
                args, 0, json.dumps([{"bucket": "skipping", "name": "Request preview", "state": "SKIPPED"}]), ""
            )
            if args[:3] == ["gh", "pr", "checks"]
            else subprocess.CompletedProcess(args, 0, "", "")
        )
        auto_review.save_state({"prs": {}})
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.model.call_count, 2)

    def test_targeted_run_bypasses_ci_gate(self) -> None:
        self.command.side_effect = lambda args, **kw: (
            subprocess.CompletedProcess(args, 1, json.dumps([{"bucket": "fail", "name": "test"}]), "")
            if args[:3] == ["gh", "pr", "checks"]
            else subprocess.CompletedProcess(args, 0, "", "")
        )
        self.assertEqual(self.run_review(targeted=True), 0)
        self.model.assert_called_once()

    def test_bitbucket_commit_statuses_gate_reviews(self) -> None:
        self.pr = dataclasses.replace(
            self.pr,
            repo=dataclasses.replace(self.pr.repo, platform="bitbucket", remote_url="git@bitbucket.org:yeroinc/backend.git"),
        )
        auto_review.BITBUCKET_CREDENTIALS_FILE.write_text(
            '[bitbucket]\nemail = "dev@example.com"\napi_token = "tok"\n', encoding="utf-8"
        )

        def mock_statuses(statuses: list[dict[str, str]]):
            resp = MagicMock()
            resp.__enter__.return_value.read.return_value = json.dumps({"values": statuses}).encode("utf-8")
            return resp

        with patch.object(auto_review.urllib.request, "urlopen") as urlopen:
            urlopen.return_value = mock_statuses([{"key": "ci/circleci: build", "state": "INPROGRESS"}])
            self.assertEqual(self.run_review(), 0)
            self.model.assert_not_called()

            urlopen.return_value = mock_statuses([{"key": "ci/circleci: build", "state": "FAILED"}])
            self.assertEqual(self.run_review(), 0)
            self.model.assert_not_called()

            urlopen.return_value = mock_statuses([{"key": "ci/circleci: build", "state": "SUCCESSFUL"}])
            self.assertEqual(self.run_review(), 0)
            self.model.assert_called_once()

    def test_bitbucket_pipelines_gate_reviews_without_rest_auth(self) -> None:
        self.pr = dataclasses.replace(
            self.pr,
            repo=dataclasses.replace(self.pr.repo, platform="bitbucket"),
            head_sha="abc1234567",
        )

        def set_pipelines(pipelines: list[dict[str, object]]) -> None:
            self.command.side_effect = lambda args, **kw: (
                subprocess.CompletedProcess(args, 0, json.dumps(pipelines), "")
                if args[:4] == ["bb", "-o", "json", "pipeline"]
                else subprocess.CompletedProcess(args, 0, "", "")
            )

        set_pipelines([{
            "target": {"commit": {"hash": "abc1234567"}, "ref_name": "feature", "selector": {"pattern": ""}},
            "state": {"name": "IN_PROGRESS"},
        }])
        self.assertEqual(self.run_review(), 0)
        self.model.assert_not_called()

        set_pipelines([{
            "target": {"commit": {"hash": "abc1234567"}, "ref_name": "feature", "selector": {"pattern": ""}},
            "state": {"name": "COMPLETED", "result": {"name": "FAILED"}},
        }])
        self.assertEqual(self.run_review(), 0)
        self.model.assert_not_called()

        set_pipelines([
            {
                "target": {"commit": {"hash": "abc1234567"}, "ref_name": "feature", "selector": {"pattern": ""}},
                "state": {"name": "COMPLETED", "result": {"name": "SUCCESSFUL"}},
            },
            {
                "target": {"commit": {"hash": "abc1234567"}, "ref_name": "feature", "selector": {"pattern": ""}},
                "state": {"name": "COMPLETED", "result": {"name": "FAILED"}},
            },
        ])
        self.assertEqual(self.run_review(), 0)
        self.model.assert_called_once()

    def test_bitbucket_missing_auth_warns_or_blocks_based_on_config(self) -> None:
        self.pr = dataclasses.replace(
            self.pr,
            repo=dataclasses.replace(self.pr.repo, platform="bitbucket"),
        )
        self.config["require_bitbucket_ci_auth"] = True
        self.assertEqual(self.run_review(), 0)
        self.model.assert_not_called()
        self.assertTrue(any("ci-unconfigured" in call.args[0] for call in self.log.call_args_list))

    def test_ensemble_synthesizes_and_deduplicates_findings(self) -> None:
        self.codex.return_value = {
            "overview": "Missing tenant check on update handler.",
            "recommended_verdict": "Request changes",
            "inline_comments": [
                {
                    "path": "api/update.go",
                    "line": 42,
                    "side": "RIGHT",
                    "severity": "Blocking",
                    "body": "Missing tenant authorization check before updating record.",
                },
                {
                    "path": "api/update.go",
                    "line": 70,
                    "side": "RIGHT",
                    "severity": "Nit",
                    "body": "Rename variable x to orgID for clarity.",
                },
            ],
        }
        self.model.return_value = {
            "overview": "Query needs timeout context and update handler lacks tenant check.",
            "recommended_verdict": "Comment only",
            "inline_comments": [
                {
                    "path": "api/update.go",
                    "line": 43,
                    "side": "RIGHT",
                    "severity": "Suggestion",
                    "body": "Tenant authorization check is missing before updating the record.",
                },
                {
                    "path": "dao/store.go",
                    "line": 19,
                    "side": "RIGHT",
                    "severity": "Suggestion",
                    "body": "Propagate request context to the database query.",
                },
            ],
        }
        self.assertEqual(self.run_review(reviewer="ensemble"), 0)
        self.github.assert_called_once()
        posted_review = self.github.call_args.args[2]
        self.assertEqual(self.github.call_args.args[5], "ensemble")
        self.assertEqual(posted_review["recommended_verdict"], "Request changes")
        self.assertEqual(len(posted_review["inline_comments"]), 3)
        self.assertEqual(posted_review["inline_comments"][0]["severity"], "Blocking")
        self.assertIn("GPT-6.2 Sol · Medium", posted_review["overview"])
        self.assertIn("Gemini 4 Neon · Medium", posted_review["overview"])

    def test_ensemble_approves_only_when_both_approve(self) -> None:
        self.codex.return_value = CLEAN_REVIEW
        self.model.return_value = BLOCKING_REVIEW
        self.assertEqual(self.run_review(reviewer="ensemble"), 0)
        self.assertFalse(any("--approve" in cmd for cmd in self.command_calls()))
        self.github.assert_called_once()

        self.github.reset_mock()
        self.command.reset_mock()
        auto_review.save_state({"prs": {}})
        self.model.return_value = CLEAN_REVIEW
        self.assertEqual(self.run_review(reviewer="ensemble"), 0)
        approvals = [cmd for cmd in self.command_calls() if cmd[:3] == ["gh", "pr", "review"] and "--approve" in cmd]
        self.assertEqual(len(approvals), 1)
        body = next(
            call.kwargs["input_text"]
            for call in self.command.call_args_list
            if call.args and call.args[0][:3] == ["gh", "pr", "review"] and "--approve" in call.args[0]
        )
        self.assertIn("GPT-6.2 Sol · Medium + Gemini 4 Neon · Medium", body)

    def test_ensemble_runs_available_model_on_quota_and_retries_missing_later(self) -> None:
        self.codex.side_effect = auto_review.ReviewQuotaExhausted("Resets in 1m.")
        self.model.return_value = BLOCKING_REVIEW
        args = argparse.Namespace(repo=None, pr=None, dry_run=False, reviewer="ensemble")

        with (
            patch.object(auto_review, "collect_all_prs", return_value=[self.pr]),
            patch.object(auto_review.time, "time", return_value=1000) as clock,
        ):
            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 1)
            self.model.assert_called_once()
            self.github.assert_called_once_with(
                self.pr, self.pr.head_sha, BLOCKING_REVIEW, {}, "Correctness and safety", "agy"
            )
            state = auto_review.load_state()
            entry = state["prs"][self.pr.state_key]
            self.assertEqual(entry["review_count"], 1)
            self.assertEqual(entry["pending_reviewers"], ["codex"])
            self.assertEqual(state["codex_quota_resume_at"], 1060)

            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 0)
            self.model.assert_called_once()

            clock.return_value = 1061
            self.codex.side_effect = None
            self.codex.return_value = CLEAN_REVIEW
            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 0)
            self.assertEqual(self.codex.call_count, 2)
            self.assertIn("Correctness and safety", self.codex.call_args.args[0])
            self.model.assert_called_once()
            final_entry = auto_review.load_state()["prs"][self.pr.state_key]
            self.assertEqual(final_entry["review_count"], 1)
            self.assertNotIn("pending_reviewers", final_entry)
