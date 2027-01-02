from __future__ import annotations

import importlib.machinery
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CONFIGS_REPO = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("pr_auto_fix", str(CONFIGS_REPO / "mac/bin/pr-auto-fix"))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = mod
loader.exec_module(mod)


class PrAutoFixTests(unittest.TestCase):
    def test_human_decision_prevents_push_of_other_automated_fixes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pr = mod.PullRequest(
                mod.RepoInfo("oneTrickUI", root, "github", ""), "169", "Review work", "bot", "branch", "main", "head", False,
            )
            threads = [
                mod.ReviewThread("a", "a", "a.ts", 1, "reviewer", "Mechanical change"),
                mod.ReviewThread("b", "b", "b.ts", 2, "reviewer", "Product decision"),
            ]
            result = {"results": [
                {"thread_id": "a", "decision": "fixed", "summary": "Mechanical fix"},
                {"thread_id": "b", "decision": "human_review", "summary": "Which behavior should we keep?"},
            ]}
            with (
                patch.object(mod.pr_handoffs, "ROOT", root / "handoffs"),
                patch.object(mod, "WORKTREE_ROOT", root),
                patch.object(mod, "STATE_FILE", root / "fix-state.json"),
                patch.object(mod, "run_agent", return_value=result),
                patch.object(mod, "run_cmd", return_value=subprocess.CompletedProcess([], 0, "", "")) as command,
                patch.object(mod, "post_reply") as reply,
                patch.object(mod, "run_repo_checks") as checks,
            ):
                with mod.pr_handoffs.claim(pr.state_key) as claimed:
                    self.assertTrue(claimed)
                    mod.handle_pr(pr, threads, {}, {"prs": {}})
                self.assertTrue(mod.pr_handoffs.is_held(pr.state_key))
                self.assertIn("Which behavior should we keep?", mod.pr_handoffs.read(pr.state_key)["reason"])
                self.assertFalse(any("push" in call.args[0] for call in command.call_args_list))
                self.assertTrue(any("--request-changes" in call.args[0] for call in command.call_args_list))
                reply.assert_not_called()
                checks.assert_not_called()

    def test_is_allowed_author_matches_case_insensitively(self) -> None:
        allowed = ["Shannor", "1-trick-ticket-bot[bot]", "app/1-trick-ticket-bot"]
        self.assertTrue(mod.is_allowed_author("Shannor", allowed))
        self.assertTrue(mod.is_allowed_author("shannor", allowed))
        self.assertTrue(mod.is_allowed_author("1-trick-ticket-bot[bot]", allowed))
        self.assertTrue(mod.is_allowed_author("app/1-trick-ticket-bot", allowed))
        self.assertFalse(mod.is_allowed_author("teammate", allowed))
        self.assertFalse(mod.is_allowed_author("", allowed))

    def test_build_agent_prompt_includes_threads_and_human_escalation_rule(self) -> None:
        repo = mod.RepoInfo("oneTrick", Path("/tmp/oneTrick"), "github", "git@github.com:Shannor/OneTrick.git")
        pr = mod.PullRequest(repo, "42", "Fix bug", "Shannor", "fix/42", "main", "abc123", False)
        threads = [
            mod.ReviewThread("t1", "101", "core/service.go", 25, "reviewer", "Check nil pointer"),
        ]
        prompt = mod.build_agent_prompt(pr, threads)
        self.assertIn("core/service.go:25", prompt)
        self.assertIn("human_review", prompt)
        self.assertIn("pr-comments-review", prompt)
        self.assertIn("use-modern-go", prompt)

    def test_parse_github_owner_repo(self) -> None:
        self.assertEqual(mod.parse_github_owner_repo("git@github.com:Shannor/OneTrick.git"), ("Shannor", "OneTrick"))
        self.assertEqual(mod.parse_github_owner_repo("https://github.com/Shannor/OneTrickUI"), ("Shannor", "OneTrickUI"))
        self.assertIsNone(mod.parse_github_owner_repo("git@bitbucket.org:yeroinc/backend.git"))

    def test_harness_check_cmd_maps_known_repos(self) -> None:
        self.assertEqual(mod.harness_check_cmd("webapp")[-1], "check")
        self.assertIn("eventx-ui-harness", mod.harness_check_cmd("webapp")[0])
        self.assertEqual(mod.harness_check_cmd("oneTrick")[-2:], ["--scope", "backend"])
        self.assertEqual(mod.harness_check_cmd("oneTrickUI")[-2:], ["--scope", "ui"])
        self.assertIsNone(mod.harness_check_cmd("other-repo"))

    def test_post_reply_uses_bitbucket_comment_flag(self) -> None:
        import subprocess
        from unittest.mock import patch

        repo = mod.RepoInfo("webapp", Path("/tmp/webapp"), "bitbucket", "git@bitbucket.org:yeroinc/webapp.git")
        pr = mod.PullRequest(repo, "392", "Test", "Shannor", "fix/392", "main", "abc", False)
        thread = mod.ReviewThread("934179696", "934179696", "a.ts", 10, "reviewer", "fix this")
        with (
            patch.object(mod, "bitbucket_bot_auth_header", return_value=None),
            patch.object(mod, "run_cmd", return_value=subprocess.CompletedProcess([], 0, "", "")) as mock_cmd,
            patch.object(mod, "resolve_bitbucket_comment") as mock_resolve,
        ):
            self.assertTrue(mod.post_reply(pr, thread, "Fixed", resolve=True))
        args = mock_cmd.call_args.args[0]
        self.assertIn("--comment", args)
        self.assertNotIn("--content", args)
        mock_resolve.assert_called_once_with(pr, "934179696")

    def test_post_summary_comment_posts_overview_summary(self) -> None:
        import subprocess
        from unittest.mock import patch

        repo = mod.RepoInfo("webapp", Path("/tmp/webapp"), "bitbucket", "git@bitbucket.org:yeroinc/webapp.git")
        pr = mod.PullRequest(repo, "392", "Test", "Shannor", "fix/392", "main", "abc", False)
        with (
            patch.object(mod, "bitbucket_bot_auth_header", return_value=None),
            patch.object(mod, "run_cmd", return_value=subprocess.CompletedProcess([], 0, "", "")) as mock_cmd,
        ):
            ok = mod.post_summary_comment(pr, "bcea66f6", ["`a.ts:10` — fixed"], ["`b.ts:20` — needs design call"])
        self.assertTrue(ok)
        args = mock_cmd.call_args.args[0]
        self.assertIn("--comment", args)
        body = args[args.index("--comment") + 1]
        self.assertIn("bcea66f6", body)
        self.assertIn("Fixed & resolved (1)", body)
        self.assertIn("Left for human judgment (1)", body)

    def test_run_repo_checks_sets_tz_utc(self) -> None:
        import subprocess
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            wt = Path(tmp)
            (wt / "go.mod").write_text("module example.com/test\n", encoding="utf-8")
            with (
                patch.object(mod, "harness_check_cmd", return_value=None),
                patch.object(mod, "run_cmd", return_value=subprocess.CompletedProcess([], 0, "", "")) as mock_cmd,
            ):
                ok, detail = mod.run_repo_checks(wt, "backend")
        self.assertTrue(ok)
        self.assertEqual(detail, "checks passed")
        self.assertEqual(mock_cmd.call_args_list[0].kwargs.get("extra_env"), {"TZ": "UTC"})
        self.assertEqual(mock_cmd.call_args_list[1].kwargs.get("extra_env"), {"TZ": "UTC"})

    def test_bot_commit_identity_args_uses_bot_per_platform(self) -> None:
        gh_args = mod.bot_commit_identity_args("github")
        self.assertIn("user.name=1-trick-ticket-bot[bot]", gh_args)
        self.assertIn("user.email=6127270+1-trick-ticket-bot[bot]@users.noreply.github.com", gh_args)
        bb_args = mod.bot_commit_identity_args("bitbucket")
        self.assertIn("user.name=Shannor Agent", bb_args)
        self.assertTrue(any(a.startswith("user.email=") for a in bb_args))


    def test_filter_threads_skips_non_blocking_on_approved_pr(self) -> None:
        suggestion = mod.ReviewThread("t1", "1", "a.ts", 10, "bot", "**[Suggestion]** minor style tweak")
        blocking = mod.ReviewThread("t2", "2", "a.ts", 20, "bot", "**[Blocking]** real bug")
        human = mod.ReviewThread("t3", "3", "", None, "Shannor", "Please adjust spacing", is_top_level=True)
        threads = [suggestion, blocking, human]

        approved = mod.filter_threads_for_verdict(threads, {"verdict": "Approve with comments"})
        self.assertEqual([t.thread_id for t in approved], ["t2", "t3"])

        req_changes = mod.filter_threads_for_verdict(threads, {"verdict": "Request changes"})
        self.assertEqual([t.thread_id for t in req_changes], ["t1", "t2", "t3"])

    def test_parse_fix_log_matches_paused_entry_with_trailing_colon(self) -> None:
        sys.path.insert(0, str(CONFIGS_REPO / "mac/lib"))
        import review_activity

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "launchd.log"
            lock = Path(tmp) / "run.lock"
            lock.write_text("", encoding="utf-8")
            log.write_text(
                "[2026-12-31 20:44:16] Auto-fixing 5 thread(s) on github:oneTrickUI#171 ([OT-173]: Add Restore)...\n"
                "[2026-12-31 20:44:46] Paused automated review and fixes on github:oneTrickUI#171: needs human review.\n",
                encoding="utf-8",
            )
            with patch.object(review_activity, "is_lock_held", return_value=True):
                self.assertIsNone(review_activity.parse_fix_log(log, lock))

    def test_pick_next_agent_alternates_and_respects_override(self) -> None:
        cfg = json.loads(json.dumps(mod.DEFAULT_CONFIG)) if "json" in globals() else dict(mod.DEFAULT_CONFIG)
        state: dict = {}
        self.assertEqual(mod.pick_next_agent(cfg, state), "codex")
        self.assertEqual(mod.pick_next_agent(cfg, state), "agy")
        self.assertEqual(mod.pick_next_agent(cfg, state), "codex")
        cfg["agent"] = "agy"
        self.assertEqual(mod.pick_next_agent(cfg, state), "agy")


if __name__ == "__main__":
    unittest.main()
