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
        self.enterContext(patch.object(auto_review.pr_handoffs, "ROOT", state_dir / "handoffs"))
        self.enterContext(patch.object(auto_review, "BITBUCKET_CREDENTIALS_FILE", state_dir / "credentials.toml"))
        self.enterContext(
            patch.dict(auto_review._GITHUB_APP_CACHE, {"installations": {}, "tokens": {}, "app_logins": {}}, clear=True)
        )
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
        self.post_github_review = auto_review.post_github_review
        self.post_bitbucket_review = auto_review.post_bitbucket_review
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

        # New commit triggers pass 2 automatically on a scheduled run; unchanged head is skipped.
        self.pr = dataclasses.replace(self.pr, head_sha="head-2")
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.model.call_count, 2)
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.model.call_count, 2)

        # Another commit triggers pass 3 automatically; further commits stop at the 3-pass cap.
        self.pr = dataclasses.replace(self.pr, head_sha="head-3")
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.model.call_count, 3)
        self.pr = dataclasses.replace(self.pr, head_sha="head-4")
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(self.run_review(targeted=True), 0)
        self.assertEqual(self.model.call_count, 3)
        self.github.assert_not_called()

        prompts = [call.args[0] for call in self.model.call_args_list]
        self.assertIn("Review Pass 1 of 3: Correctness and safety", prompts[0])
        self.assertNotIn("Final automated review pass", prompts[0])
        self.assertIn("Review Pass 2 of 3: Architecture and performance", prompts[1])
        self.assertIn("git diff head-1..HEAD", prompts[1])
        self.assertNotIn("Final automated review pass", prompts[1])
        self.assertIn("Review Pass 3 of 3: Fix verification and test coverage", prompts[2])
        self.assertIn("Final automated review pass (3 of 3)", prompts[2])
        self.assertIn("Last reviewed head: head-2", prompts[2])
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["review_count"], 3)
        self.assertEqual(entry["status"], "reviewed")
        self.assertEqual(entry["verdict"], "Approve")
        self.assertNotIn("handed_off", entry)

    def test_blocking_human_handoff_on_first_pass_overrides_approval(self) -> None:
        self.model.return_value = {
            "overview": "Which behavior should users see in this case?",
            "recommended_verdict": "Approve with comments",
            "human_review_required": True,
            "inline_comments": [
                {"path": "app.ts", "line": 1, "side": "RIGHT", "severity": "Suggestion", "body": "Ask the product owner."},
            ],
        }
        with (
            patch.object(auto_review, "notify_human_review") as notify,
            patch.object(auto_review, "run_post_review_hooks") as hooks,
        ):
            self.assertEqual(self.run_review(reviewer="ensemble"), 0)
            notify.assert_called_once_with(self.pr)
            self.assertTrue(hooks.call_args.kwargs["handed_off"])
            self.assertIn("Handing Off to Human Reviewer", self.github.call_args.kwargs["handoff_note"])
            self.assertFalse(self.github.call_args.kwargs.get("approve", False))
            entry = auto_review.load_state()["prs"][self.pr.state_key]
            self.assertEqual(entry["verdict"], "Request changes")
            self.assertEqual(entry["review_count"], 1)
            self.assertTrue(entry["human_review_required"])

            self.pr = dataclasses.replace(self.pr, head_sha="head-2")
            self.assertEqual(self.run_review(reviewer="ensemble"), 0)
            self.assertEqual(self.run_review(reviewer="ensemble", targeted=True), 0)
            self.model.assert_called_once()
            notify.assert_called_once()
            self.assertTrue(auto_review.pr_handoffs.is_held(self.pr.state_key))

            with auto_review.pr_handoffs.claim(self.pr.state_key) as claimed:
                self.assertTrue(claimed)
                self.assertTrue(auto_review.pr_handoffs.resume(self.pr.state_key, "Keep the existing behavior.", entry))
            self.model.return_value = CLEAN_REVIEW
            self.assertEqual(self.run_review(reviewer="ensemble", targeted=True), 0)
            self.assertIn("Keep the existing behavior.", self.model.call_args.args[0])
            self.assertEqual(auto_review.load_state()["prs"][self.pr.state_key]["verdict"], "Approve")
            self.assertFalse(auto_review.pr_handoffs.is_held(self.pr.state_key))

    def test_github_review_history_tracks_requests_without_an_aggregate_decision(self) -> None:
        request = {"author": {"login": "reviewer"}, "state": "CHANGES_REQUESTED", "submittedAt": "2026-12-30T23:12:26Z"}
        comment = dict(request, state="COMMENTED", submittedAt="2026-12-30T23:15:00Z")
        other_approval = dict(request, author={"login": "other"}, state="APPROVED", submittedAt="2026-12-30T23:20:00Z")
        same_approval = dict(other_approval, author={"login": "reviewer"}, submittedAt="2026-12-30T23:25:55Z")
        pr = {"reviewDecision": "", "reviews": [other_approval, request, comment]}
        self.assertEqual(auto_review.github_change_requests(pr), (True, request["submittedAt"]))
        pr["reviews"].append(same_approval)
        self.assertEqual(auto_review.github_change_requests(pr), (False, request["submittedAt"]))

    def test_native_change_request_when_review_has_no_inline_comments(self) -> None:
        self.post_github_review(self.pr, self.pr.head_sha, BLOCKING_REVIEW, {}, "Safety", "agy")
        self.assertIn(["gh", "pr", "review", "42", "--request-changes", "--body-file", "-"], self.command_calls())

        self.command.reset_mock()
        with patch.object(auto_review, "bitbucket_bot_auth_header", return_value=None):
            self.post_bitbucket_review(self.pr, BLOCKING_REVIEW, {}, "Safety", "agy")
        self.assertIn(["bb", "pullrequest", "request-changes", "42"], self.command_calls())
        self.assertFalse(any("approve" in command for command in self.command_calls()))

    def test_final_pass_with_findings_hands_off_to_human(self) -> None:
        self.model.return_value = BLOCKING_REVIEW
        self.assertEqual(self.run_review(), 0)
        self.assertNotIn("handoff_note", self.github.call_args.kwargs)

        self.pr = dataclasses.replace(self.pr, head_sha="head-2")
        self.assertEqual(self.run_review(), 0)
        self.assertNotIn("handoff_note", self.github.call_args.kwargs)

        self.pr = dataclasses.replace(self.pr, head_sha="head-3")
        self.assertEqual(self.run_review(), 0)
        handoff_note = self.github.call_args.kwargs.get("handoff_note") or ""
        self.assertIn("Handing Off to Human Reviewer", handoff_note)
        self.assertIn("3 of 3", handoff_note)
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["review_count"], 3)
        self.assertTrue(entry["handed_off"])
        self.assertEqual(entry["status"], "reviewed")

        rendered = auto_review.format_summary_body(
            BLOCKING_REVIEW["overview"],
            BLOCKING_REVIEW["recommended_verdict"],
            [],
            "Fix verification and test coverage",
            "agy",
            handoff_note=handoff_note,
        )
        self.assertIn("### Handing Off to Human Reviewer", rendered)

    def test_final_pass_comment_only_without_inline_comments_approves(self) -> None:
        auto_review.save_state({
            "prs": {
                self.pr.state_key: {
                    "head_sha": "head-2",
                    "review_count": 2,
                    "status": "reviewed",
                }
            }
        })
        self.pr = dataclasses.replace(self.pr, head_sha="head-3")
        self.model.return_value = {
            "overview": "Remaining edge case to double-check manually.",
            "recommended_verdict": "Comment only",
            "inline_comments": [],
        }
        self.assertEqual(self.run_review(), 0)
        approvals = [cmd for cmd in self.command_calls() if cmd[:3] == ["gh", "pr", "review"] and "--approve" in cmd]
        self.assertEqual(len(approvals), 1)
        self.github.assert_not_called()
        entry = auto_review.load_state()["prs"][self.pr.state_key]
        self.assertEqual(entry["verdict"], "Approve")
        self.assertNotIn("handed_off", entry)
        self.assertEqual(entry["review_count"], 3)

    def test_three_tier_approval_policy(self) -> None:
        def make_comment(severity: str, line: int) -> dict[str, object]:
            return {"path": "app.py", "line": line, "side": "RIGHT", "severity": severity, "body": f"{severity} {line}"}

        # Nits alone are dropped and approved cleanly.
        self.model.return_value = {
            "overview": "Tiny wording tweaks.",
            "recommended_verdict": "Comment only",
            "inline_comments": [make_comment("Nit", 1), make_comment("Nit", 2)],
        }
        self.assertEqual(self.run_review(), 0)
        self.assertEqual(len([c for c in self.command_calls() if c[:3] == ["gh", "pr", "review"] and "--approve" in c]), 1)
        self.github.assert_not_called()

        # Suggestions under 10 approve with comments (even if model said Request changes) and drop nits.
        auto_review.save_state({"prs": {}})
        self.command.reset_mock()
        self.model.return_value = {
            "overview": "Two suggestions.",
            "recommended_verdict": "Request changes",
            "inline_comments": [make_comment("Suggestion", 1), make_comment("Suggestion", 2), make_comment("Nit", 3)],
        }
        self.assertEqual(self.run_review(), 0)
        self.github.assert_called_once()
        posted = self.github.call_args.args[2]
        self.assertEqual(posted["recommended_verdict"], "Approve with comments")
        self.assertEqual([c["severity"] for c in posted["inline_comments"]], ["Suggestion", "Suggestion"])
        self.assertTrue(self.github.call_args.kwargs.get("approve"))

        # 10+ Suggestions block approval.
        auto_review.save_state({"prs": {}})
        self.github.reset_mock()
        self.model.return_value = {
            "overview": "Many suggestions.",
            "recommended_verdict": "Approve with comments",
            "inline_comments": [make_comment("Suggestion", i) for i in range(1, 11)],
        }
        self.assertEqual(self.run_review(), 0)
        self.github.assert_called_once()
        self.assertEqual(self.github.call_args.args[2]["recommended_verdict"], "Request changes")
        self.assertFalse(self.github.call_args.kwargs.get("approve", False))

        # include_nits=True keeps nits and still approves with comments.
        auto_review.save_state({"prs": {}})
        self.github.reset_mock()
        self.config["include_nits"] = True
        self.model.return_value = {
            "overview": "One nit.",
            "recommended_verdict": "Comment only",
            "inline_comments": [make_comment("Nit", 1)],
        }
        self.assertEqual(self.run_review(), 0)
        self.github.assert_called_once()
        self.assertEqual(self.github.call_args.args[2]["recommended_verdict"], "Approve with comments")
        self.assertEqual([c["severity"] for c in self.github.call_args.args[2]["inline_comments"]], ["Nit"])
        self.assertTrue(self.github.call_args.kwargs.get("approve"))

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

    def test_check_circleci_ci_tracks_pipeline_and_workflow_statuses(self) -> None:
        pr = auto_review.PullRequest(
            repo=auto_review.RepoInfo("backend", self.pr.repo.path, "bitbucket", "git@bitbucket.org:yeroinc/backend.git"),
            pr_id="596",
            title="Test",
            body="",
            author="dev",
            author_login="dev",
            source_branch="EX-690-admin",
            dest_branch="master",
            head_sha="abc123def",
            is_draft=False,
            updated_at="",
            url="",
        )
        cfg = {**self.config, "circleci_token": "cc-tok"}

        class FakeResp:
            def __init__(self, payload: dict) -> None:
                self._payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return json.dumps(self._payload).encode("utf-8")

        def make_opener(pipelines: list[dict], workflows: list[dict]):
            def fake_open(req, timeout=0):
                if "/workflow" in req.full_url:
                    return FakeResp({"items": workflows})
                return FakeResp({"items": pipelines})
            return fake_open

        with patch.object(auto_review.urllib.request, "urlopen", side_effect=make_opener([], [])):
            self.assertEqual(auto_review.check_circleci_ci(pr, cfg), (False, "ci-pending"))

        p_ok = [{"id": "pid-1", "state": "created", "vcs": {"revision": "abc123def456"}}]
        with patch.object(auto_review.urllib.request, "urlopen", side_effect=make_opener(p_ok, [{"status": "running"}])):
            self.assertEqual(auto_review.check_circleci_ci(pr, cfg), (False, "ci-pending"))

        with patch.object(auto_review.urllib.request, "urlopen", side_effect=make_opener(p_ok, [{"status": "success"}, {"status": "failed"}])):
            self.assertEqual(auto_review.check_circleci_ci(pr, cfg), (False, "ci-failed"))

        with patch.object(auto_review.urllib.request, "urlopen", side_effect=make_opener(p_ok, [{"status": "success"}])):
            self.assertEqual(auto_review.check_circleci_ci(pr, cfg), (True, "ci-passed"))

        p_multi = [
            {"id": "pid-1", "state": "created", "vcs": {"revision": "abc123def456"}},
            {"id": "pid-2", "state": "created", "vcs": {"revision": "abc123def456"}},
        ]
        def open_multi(req, timeout=20):
            if "/pipeline/pid-1/workflow" in req.full_url:
                return FakeResp({"items": [{"status": "success"}]})
            if "/pipeline/pid-2/workflow" in req.full_url:
                return FakeResp({"items": [{"status": "running"}]})
            return FakeResp({"items": p_multi})
        with patch.object(auto_review.urllib.request, "urlopen", side_effect=open_multi):
            self.assertEqual(auto_review.check_circleci_ci(pr, cfg), (False, "ci-pending"))

    def test_fetch_circleci_failure_details_returns_failed_jobs_and_urls(self) -> None:
        pr = auto_review.PullRequest(
            repo=auto_review.RepoInfo("backend", self.pr.repo.path, "bitbucket", "git@bitbucket.org:yeroinc/backend.git"),
            pr_id="591",
            title="Test",
            body="",
            author="dev",
            author_login="dev",
            source_branch="EX-672",
            dest_branch="master",
            head_sha="f235962097",
            is_draft=False,
            updated_at="",
            url="",
        )
        cfg = {**self.config, "circleci_token": "cc-tok"}

        def fake_get(url: str, _token: str) -> dict:
            if "/pipeline?" in url:
                return {"items": [{"id": "pid-9", "number": 2250, "vcs": {"revision": "f235962097abc"}}]}
            if url.endswith("/workflow"):
                return {"items": [{"id": "wf-1", "name": "build-and-test", "status": "failed"}]}
            if url.endswith("/job"):
                return {
                    "items": [
                        {"name": "build", "status": "success", "job_number": 100},
                        {"name": "test", "status": "failed", "job_number": 101},
                    ]
                }
            return {}

        with patch.object(auto_review, "_circleci_get", side_effect=fake_get):
            failures = auto_review.fetch_circleci_failure_details(pr, cfg)

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["name"], "test")
        self.assertEqual(failures[0]["status"], "failed")
        self.assertIn("/workflows/wf-1/jobs/101", failures[0]["web_url"])

    def test_check_bitbucket_ci_waits_when_ci_config_exists_and_no_statuses_yet(self) -> None:
        ci_file = self.pr.repo.path / ".circleci" / "config.yml"
        ci_file.parent.mkdir(parents=True, exist_ok=True)
        ci_file.write_text("version: 2.1\n", encoding="utf-8")
        pr = auto_review.PullRequest(
            repo=auto_review.RepoInfo("backend", self.pr.repo.path, "bitbucket", "git@bitbucket.org:yeroinc/backend.git"),
            pr_id="596",
            title="Test",
            body="",
            author="dev",
            author_login="dev",
            source_branch="feat",
            dest_branch="master",
            head_sha="abc123",
            is_draft=False,
            updated_at="",
            url="",
        )
        with (
            patch.object(auto_review, "bitbucket_auth_header", return_value="Basic abc"),
            patch.object(auto_review, "fetch_bitbucket_commit_statuses", return_value=[]),
            patch.object(auto_review, "check_bitbucket_pipelines", return_value=None),
        ):
            self.assertEqual(auto_review.check_bitbucket_ci(pr, self.config), (False, "ci-pending"))

        with (
            patch.object(auto_review, "bitbucket_auth_header", return_value=None),
            patch.object(auto_review, "check_bitbucket_pipelines", return_value=None),
        ):
            self.assertEqual(auto_review.check_bitbucket_ci(pr, self.config), (False, "ci-pending"))

        ci_file.unlink()
        with (
            patch.object(auto_review, "bitbucket_auth_header", return_value="Basic abc"),
            patch.object(auto_review, "fetch_bitbucket_commit_statuses", return_value=[]),
            patch.object(auto_review, "check_bitbucket_pipelines", return_value=None),
        ):
            self.assertEqual(auto_review.check_bitbucket_ci(pr, self.config), (True, "ci-none"))

    def test_bitbucket_bot_auth_header_and_rest_posting(self) -> None:
        self.assertIsNone(auto_review.bitbucket_bot_auth_header({}))
        self.assertEqual(
            auto_review.bitbucket_bot_auth_header({"bitbucket_bot_token": "tok123"}),
            "Bearer tok123",
        )
        basic = auto_review.bitbucket_bot_auth_header({
            "bitbucket_bot_email": "bot@example.com",
            "bitbucket_bot_api_token": "secret",
        })
        self.assertTrue(basic and basic.startswith("Basic "))

        pr = auto_review.PullRequest(
            repo=auto_review.RepoInfo("backend", self.pr.repo.path, "bitbucket", "git@bitbucket.org:team/backend.git"),
            pr_id="99",
            title="Test PR",
            body="",
            author="dev",
            author_login="dev",
            source_branch="feat",
            dest_branch="master",
            head_sha="abc123",
            is_draft=False,
            updated_at="",
            url="",
        )
        review = {
            "overview": "Looks good overall.",
            "recommended_verdict": "Approve with comments",
            "inline_comments": [{"path": "a.go", "line": 10, "side": "RIGHT", "severity": "Suggestion", "body": "Rename var."}],
        }
        calls: list[tuple[str, str, dict]] = []

        def fake_post(_pr, auth, path, payload):
            calls.append((auth, path, payload))
            return True, ""

        with (
            patch.object(auto_review, "bitbucket_api_post", side_effect=fake_post),
            patch.object(auto_review, "run_cmd") as run_mock,
        ):
            posted, folded = self.post_bitbucket_review(
                pr,
                review,
                {},
                "Correctness and safety",
                "ensemble",
                config={"bitbucket_bot_token": "bot-tok"},
            )

        self.assertEqual((posted, folded), (1, 0))
        run_mock.assert_not_called()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "Bearer bot-tok")
        self.assertEqual(calls[0][1], "/pullrequests/99/comments")
        self.assertEqual(calls[0][2]["inline"], {"path": "a.go", "to": 10})
        self.assertEqual(calls[1][1], "/pullrequests/99/comments")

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

    def test_comment_only_without_inline_comments_is_approved(self) -> None:
        self.model.return_value = {
            "overview": "A nonblocking note.",
            "recommended_verdict": "Comment only",
            "inline_comments": [],
        }
        self.assertEqual(self.run_review(), 0)
        approvals = [cmd for cmd in self.command_calls() if cmd[:3] == ["gh", "pr", "review"] and "--approve" in cmd]
        self.assertEqual(len(approvals), 1)
        self.assertEqual(auto_review.load_state()["prs"][self.pr.state_key]["verdict"], "Approve")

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

    def test_skips_draft_prs_by_default_until_ready(self) -> None:
        self.assertTrue(auto_review.DEFAULT_CONFIG["skip_drafts"])
        self.pr = dataclasses.replace(self.pr, is_draft=True)
        self.assertEqual(self.run_review(), 0)
        self.model.assert_not_called()

        self.pr = dataclasses.replace(self.pr, is_draft=False)
        self.assertEqual(self.run_review(), 0)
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
        # Blocking + Suggestion kept (duplicate merged); Nit dropped by default.
        self.assertEqual(len(posted_review["inline_comments"]), 2)
        self.assertEqual(posted_review["inline_comments"][0]["severity"], "Blocking")
        self.assertEqual(posted_review["inline_comments"][1]["severity"], "Suggestion")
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

    def test_github_credentials_are_scoped_to_gh_subprocesses(self) -> None:
        self.config["gh_config_dir"] = "~/.config/gh-reviewer"
        self.config["gh_token"] = "ghp_bot_token"
        self.config["skip_self"] = True
        expected_env = {
            "GH_CONFIG_DIR": str(Path.home() / ".config" / "gh-reviewer"),
            "GH_TOKEN": "ghp_bot_token",
        }
        self.assertIsNone(auto_review.build_github_env(dict(auto_review.DEFAULT_CONFIG)))
        self.assertEqual(auto_review.build_github_env(self.config), expected_env)

        def run(args, **kwargs):
            if args[:3] == ["gh", "api", "user"]:
                return subprocess.CompletedProcess(args, 0, "reviewer-bot\n", "")
            if args[:3] == ["gh", "pr", "list"]:
                payload = [{
                    "number": 42,
                    "title": "Update project",
                    "body": "",
                    "author": {"login": "Shannor", "name": "Shannor"},
                    "headRefName": "feature",
                    "baseRefName": "main",
                    "headRefOid": "head-1",
                    "isDraft": False,
                    "updatedAt": "",
                    "url": "",
                }]
                return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")
            if args[:3] == ["gh", "repo", "view"]:
                return subprocess.CompletedProcess(args, 0, "org/repo\n", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        self.command.side_effect = run
        with patch.object(auto_review, "project_repos", return_value=[self.pr.repo]):
            args = argparse.Namespace(repo=None, pr=None, dry_run=False, reviewer="agy")
            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 0)

        gh_calls = [call for call in self.command.call_args_list if call.args and call.args[0][0] == "gh"]
        self.assertTrue(gh_calls)
        self.assertTrue(all(call.kwargs.get("extra_env") == expected_env for call in gh_calls))

        self.command.reset_mock()
        inline_review = {
            "overview": "One inline note.",
            "recommended_verdict": "Comment only",
            "inline_comments": [
                {"path": "app.py", "line": 10, "side": "RIGHT", "severity": "Suggestion", "body": "Check nil."}
            ],
        }
        self.post_github_review(
            self.pr,
            self.pr.head_sha,
            inline_review,
            {"app.py": {"RIGHT": {10}}},
            "Correctness and safety",
            "agy",
            gh_env=expected_env,
        )
        post_gh_calls = [call for call in self.command.call_args_list if call.args and call.args[0][0] == "gh"]
        self.assertEqual(len(post_gh_calls), 2)
        self.assertTrue(all(call.kwargs.get("extra_env") == expected_env for call in post_gh_calls))

    def test_github_app_jwt_and_per_installation_token_isolation(self) -> None:
        key_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        priv_key = key_dir / "app.pem"
        pub_key = key_dir / "app.pub"
        subprocess.run(["openssl", "genrsa", "-out", str(priv_key), "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", str(priv_key), "-pubout", "-out", str(pub_key)], check=True, capture_output=True)

        jwt_token = auto_review.build_github_app_jwt("12345", priv_key)
        signing_input, sig_b64 = jwt_token.rsplit(".", 1)
        sig_bytes = auto_review.base64.urlsafe_b64decode(sig_b64 + "=" * (-len(sig_b64) % 4))
        sig_file = key_dir / "sig.bin"
        sig_file.write_bytes(sig_bytes)
        verify = subprocess.run(
            ["openssl", "dgst", "-sha256", "-verify", str(pub_key), "-signature", str(sig_file)],
            input=signing_input.encode("ascii"),
            capture_output=True,
        )
        self.assertEqual(verify.returncode, 0)
        header_b64, payload_b64 = signing_input.split(".")
        header = json.loads(auto_review.base64.urlsafe_b64decode(header_b64 + "=" * (-len(header_b64) % 4)))
        payload = json.loads(auto_review.base64.urlsafe_b64decode(payload_b64 + "=" * (-len(payload_b64) % 4)))
        self.assertEqual(header["alg"], "RS256")
        self.assertEqual(payload["iss"], "12345")

        self.config["gh_app_id"] = "12345"
        self.config["gh_app_private_key_file"] = str(priv_key)
        self.config["skip_self"] = True
        repo_a = auto_review.RepoInfo("repo-a", key_dir, "github", "git@github.com:org-a/repo-a.git")
        repo_b = auto_review.RepoInfo("repo-b", key_dir, "github", "https://github.com/org-b/repo-b.git")
        repo_missing = auto_review.RepoInfo("repo-missing", key_dir, "github", "git@github.com:org-c/repo-missing.git")

        api_calls: list[str] = []

        def fake_api(url: str, bearer_token: str, *, method: str = "GET", payload=None):
            api_calls.append(url)
            if url == "https://api.github.com/app":
                return {"slug": "my-reviewer"}
            if url == "https://api.github.com/repos/org-a/repo-a/installation":
                return {"id": 101}
            if url == "https://api.github.com/repos/org-b/repo-b/installation":
                return {"id": 202}
            if url == "https://api.github.com/repos/org-c/repo-missing/installation":
                raise RuntimeError("GitHub API GET failed (404): Not Found")
            if url == "https://api.github.com/app/installations/101/access_tokens":
                return {"token": "ghs_org_a", "expires_at": "2099-01-01T00:00:00Z"}
            if url == "https://api.github.com/app/installations/202/access_tokens":
                return {"token": "ghs_org_b", "expires_at": "2099-01-01T00:00:00Z"}
            raise AssertionError(f"Unexpected URL: {url}")

        def fake_run(args, **kwargs):
            if args[:3] == ["gh", "pr", "list"]:
                token = (kwargs.get("extra_env") or {}).get("GH_TOKEN")
                if token == "ghs_org_a":
                    pr_list = [{
                        "number": 7, "title": "PR A", "body": "",
                        "author": {"login": "Shannor", "name": "Shannor"},
                        "headRefName": "feat", "baseRefName": "main", "headRefOid": "head-a",
                        "isDraft": False, "updatedAt": "", "url": "",
                    }]
                    return subprocess.CompletedProcess(args, 0, json.dumps(pr_list), "")
                if token == "ghs_org_b":
                    pr_list = [{
                        "number": 8, "title": "PR B", "body": "",
                        "author": {"login": "my-reviewer[bot]", "name": "my-reviewer[bot]"},
                        "headRefName": "bot", "baseRefName": "main", "headRefOid": "head-b",
                        "isDraft": False, "updatedAt": "", "url": "",
                    }]
                    return subprocess.CompletedProcess(args, 0, json.dumps(pr_list), "")
            return subprocess.CompletedProcess(args, 0, "", "")

        self.command.side_effect = fake_run
        with (
            patch.object(auto_review, "github_api_json", side_effect=fake_api),
            patch.object(auto_review, "project_repos", return_value=[repo_a, repo_b, repo_missing]),
        ):
            args = argparse.Namespace(repo=None, pr=None, dry_run=False, reviewer="agy")
            self.assertEqual(auto_review.cmd_run(args, self.config, auto_review.load_state()), 0)

        # Only repo-a (authored by Shannor) should be reviewed; repo-b (authored by bot) skipped via skip_self;
        # repo-missing warned & skipped without falling back to personal gh credentials.
        self.model.assert_called_once()
        self.assertTrue(any("GitHub auth failed for repo-missing" in c.args[0] for c in self.log.call_args_list))
        self.assertFalse(any(c.args[0][:3] == ["gh", "api", "user"] for c in self.command.call_args_list if c.args))
        list_calls = [c for c in self.command.call_args_list if c.args and c.args[0][:3] == ["gh", "pr", "list"]]
        self.assertEqual([c.kwargs.get("extra_env") for c in list_calls], [{"GH_TOKEN": "ghs_org_a"}, {"GH_TOKEN": "ghs_org_b"}])
        review_calls = [c for c in self.command.call_args_list if c.args and c.args[0][:3] == ["gh", "pr", "review"]]
        self.assertEqual(len(review_calls), 1)
        self.assertEqual(review_calls[0].kwargs.get("extra_env"), {"GH_TOKEN": "ghs_org_a"})
        # Cached token reuse: access_tokens was called only once per installation even across list, ci, and review.
        self.assertEqual(api_calls.count("https://api.github.com/app/installations/101/access_tokens"), 1)

    def test_run_post_review_hooks_executes_configured_hook_with_env(self) -> None:
        cfg = dict(self.config, post_review_hooks=["echo {repo}#{pr}"])
        auto_review.run_post_review_hooks(
            self.pr,
            cfg,
            verdict="Request changes",
            inline_count=2,
            handed_off=False,
        )
        self.command.assert_called_once()
        args, kwargs = self.command.call_args
        self.assertEqual(args[0], ["/bin/bash", "-c", "echo webapp#42"])
        self.assertEqual(kwargs["extra_env"]["PR_REVIEW_VERDICT"], "Request changes")
        self.assertEqual(kwargs["extra_env"]["PR_REVIEW_INLINE_COUNT"], "2")
        self.assertEqual(kwargs["extra_env"]["PR_REVIEW_HANDED_OFF"], "false")

    def test_run_post_review_hooks_skips_auto_fix_when_handed_off(self) -> None:
        cfg = dict(self.config, auto_fix_after_review=True)
        auto_review.run_post_review_hooks(
            self.pr,
            cfg,
            verdict="Request changes",
            inline_count=2,
            handed_off=True,
        )
        self.command.assert_not_called()

    def test_blocked_pr_rereviews_on_new_commit_past_review_limit(self) -> None:
        limit = auto_review.review_limit(self.config)
        # Blocked PR with a new commit SHA continues reviewing to unblock it.
        blocked_state = {
            "prs": {
                self.pr.state_key: {
                    "status": "reviewed",
                    "review_count": limit,
                    "head_sha": "old-sha",
                    "verdict": "Request changes",
                }
            }
        }
        skip, reason = auto_review.should_skip_pr(self.pr, blocked_state, self.config, "")
        self.assertFalse(skip)
        self.assertIn("unblock-rereview", reason)

        # Unchanged HEAD still skips so it does not spin.
        same_sha = {"prs": {self.pr.state_key: dict(blocked_state["prs"][self.pr.state_key], head_sha=self.pr.head_sha)}}
        skip, reason = auto_review.should_skip_pr(self.pr, same_sha, self.config, "")
        self.assertTrue(skip)
        self.assertEqual(reason, "review-limit")

        # Hard cap (limit + 3) prevents infinite loops.
        capped = {"prs": {self.pr.state_key: dict(blocked_state["prs"][self.pr.state_key], review_count=limit + 3)}}
        skip, reason = auto_review.should_skip_pr(self.pr, capped, self.config, "")
        self.assertTrue(skip)
        self.assertEqual(reason, "review-limit")

        # Approved PRs still stop at the normal review limit.
        approved = {"prs": {self.pr.state_key: dict(blocked_state["prs"][self.pr.state_key], verdict="Approve")}}
        skip, reason = auto_review.should_skip_pr(self.pr, approved, self.config, "")
        self.assertTrue(skip)
        self.assertEqual(reason, "review-limit")
