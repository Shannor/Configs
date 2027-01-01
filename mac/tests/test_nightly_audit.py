from __future__ import annotations

import datetime as dt
import importlib.machinery
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CONFIGS_REPO = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("nightly_audit", str(CONFIGS_REPO / "mac/bin/nightly-audit"))
spec = importlib.util.spec_from_loader(loader.name, loader)
nightly = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = nightly
loader.exec_module(nightly)


class NightlyAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(nightly, "STATE_DIR", self.tmp / "state"))
        self.enterContext(patch.object(nightly, "REPORTS_DIR", self.tmp / "state" / "reports"))
        self.enterContext(patch.object(nightly, "LATEST_FILE", self.tmp / "state" / "latest.json"))
        self.enterContext(patch.object(nightly, "LOCK_FILE", self.tmp / "state" / "run.lock"))
        self.enterContext(patch.object(nightly, "PR_REVIEW_LOG_FILE", self.tmp / "launchd.log"))
        self.enterContext(patch.object(nightly, "PR_REVIEW_STATE_FILE", self.tmp / "pr-state.json"))
        self.enterContext(patch.object(nightly, "log"))
        self.config = dict(nightly.DEFAULT_CONFIG)
        self.repo = nightly.RepoInfo("oneTrickUI", self.tmp / "repo", "github", "git@github.com:Shannor/OneTrickUI.git")
        self.repo.path.mkdir(parents=True)

    def test_select_repos_defaults_and_filter(self) -> None:
        discovered = [
            nightly.RepoInfo("backend", self.tmp, "bitbucket", ""),
            nightly.RepoInfo("webapp", self.tmp, "bitbucket", ""),
            nightly.RepoInfo("sattchel", self.tmp, "github", ""),
        ]
        with patch.object(nightly, "discover_repos", return_value=discovered):
            self.assertEqual([r.name for r in nightly.select_repos(self.config)], ["backend", "webapp"])
            self.assertEqual([r.name for r in nightly.select_repos(self.config, ["sattchel"])], ["sattchel"])
            all_cfg = dict(self.config, all_repos=True)
            self.assertEqual([r.name for r in nightly.select_repos(all_cfg)], ["backend", "webapp", "sattchel"])

    def test_call_configured_model_retries_without_thinking_on_empty_content(self) -> None:
        calls: list[dict] = []

        def fake_call(*args, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise RuntimeError("LM Studio returned empty content")
            return ("ok", {"total_tokens": 10})

        with patch.object(nightly, "call_lmstudio", side_effect=fake_call):
            body, usage, telemetry = nightly._call_configured_model(self.config, "sys", "usr")

        self.assertEqual(body, "ok")
        self.assertEqual(usage, {"total_tokens": 10})
        self.assertEqual(telemetry, {"prompt_chars": 6, "retry_count": 1})
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0]["enable_thinking"])
        self.assertEqual(calls[0]["reasoning_effort"], "high")
        self.assertFalse(calls[1]["enable_thinking"])
        self.assertIsNone(calls[1]["reasoning_effort"])

    def test_ensure_model_loaded_skips_when_already_loaded_or_loads_with_context(self) -> None:
        calls: list[list[str]] = []

        def fake_cmd(args, **kw):
            calls.append(args)
            if args[1] == "ps":
                return subprocess.CompletedProcess(args, 0, "No models are currently loaded.\n", "")
            return subprocess.CompletedProcess(args, 0, "loaded\n", "")

        with (
            patch.object(nightly.shutil, "which", return_value="/usr/bin/true"),
            patch.object(nightly, "run_cmd", side_effect=fake_cmd),
        ):
            nightly.ensure_model_loaded("qwen/qwen4-35b-a3b", 65536)

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], ["/usr/bin/true", "load", "qwen/qwen4-35b-a3b", "-c", "65536", "-y"])

    def test_collect_digest_data_aggregates_metrics_and_verdicts(self) -> None:
        now = dt.datetime.now()
        ts = now.strftime("%Y-%m-%d %H:%M:%S")
        nightly.PR_REVIEW_LOG_FILE.write_text(
            "\n".join([
                f"[{ts}] Review metrics bitbucket:backend#1 (abc123): reviewer=codex outcome=posted elapsed_seconds=80.0 model_seconds=50.0 prompt_chars=1000 total_tokens=2000",
                f"[{ts}] Review metrics bitbucket:backend#1 (abc123): reviewer=agy outcome=posted elapsed_seconds=80.0 model_seconds=78.0 prompt_chars=1000 total_tokens=1500",
                f"[{ts}] Posted review 3 on bitbucket:backend#1 (Fix verification, ensemble): verdict=Request changes, handed off to human",
                f"[{ts}] WARN: Bitbucket commit status auth not configured; cannot verify CI for bitbucket:backend#1",
                f"[{ts}] WARN: real warning here",
                f"[{ts}] ERROR reviewing bitbucket:backend#2: timeout",
            ]) + "\n",
            encoding="utf-8",
        )
        nightly.PR_REVIEW_STATE_FILE.write_text(
            json.dumps({
                "prs": {
                    "bitbucket:backend#1": {
                        "reviewed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "review_count": 3,
                        "verdict": "Request changes",
                        "handed_off": True,
                        "title": "Fix bug",
                    }
                }
            }),
            encoding="utf-8",
        )
        data = nightly.collect_digest_data(days=1)
        self.assertEqual(data["pr_runs"], 1)
        self.assertEqual(data["avg_elapsed_s"], 80.0)
        self.assertEqual(data["tokens_by_reviewer"], {"codex": 2000, "agy": 1500})
        self.assertEqual(data["handed_off_count"], 1)
        self.assertEqual(data["warning_count"], 1)
        self.assertEqual(data["warning_groups"], {
            "Other warnings": {"count": 1, "first_seen": ts, "last_seen": ts},
        })
        self.assertEqual(data["error_count"], 1)
        self.assertEqual(data["verdicts"], {"Request changes": 1})
        self.assertEqual(data["latest_pass_counts"], {3: 1})

    def test_warning_groups_cover_full_window_beyond_recent_samples(self) -> None:
        now = dt.datetime.now()
        timestamps = [(now - dt.timedelta(minutes=i)).strftime("%Y-%m-%d %H:%M:%S") for i in range(20, 0, -1)]
        lines = [
            f"[{ts}] WARN: GitHub auth failed for repo-{i}: <urlopen error [Errno 8] nodename nor servname provided>"
            for i, ts in enumerate(timestamps)
        ]
        lines.append(f"[{timestamps[-1]}] WARN: op read failed for test-secret: No accounts configured")
        nightly.PR_REVIEW_LOG_FILE.write_text("\n".join(lines), encoding="utf-8")

        data = nightly.collect_digest_data()
        self.assertEqual(data["warning_count"], 21)
        self.assertEqual(len(data["warnings"]), 15)
        self.assertEqual(data["warning_groups"]["DNS resolution"], {
            "count": 20, "first_seen": timestamps[0], "last_seen": timestamps[-1],
        })
        self.assertEqual(data["warning_groups"]["1Password secret lookup"]["count"], 1)

    def test_scan_dead_code_signals_finds_large_files_todos_and_single_file_symbols(self) -> None:
        src = self.repo.path / "app.ts"
        src.write_text(
            "export function orphanHelper() {}\n"
            "// TODO: clean this up\n"
            "console.log('debug')\n"
            + ("const x = 1;\n" * 355),
            encoding="utf-8",
        )

        def fake_cmd(args, **kw):
            if "ls-files" in args:
                return subprocess.CompletedProcess(args, 0, "app.ts\n", "")
            if "grep" in args and "orphanHelper" in args:
                return subprocess.CompletedProcess(args, 0, "app.ts\n", "")
            return subprocess.CompletedProcess(args, 0, "", "")

        with patch.object(nightly, "run_cmd", side_effect=fake_cmd):
            signals = nightly.scan_dead_code_signals(self.repo, large_file_lines=350)

        self.assertEqual(signals["source_files_scanned"], 1)
        self.assertEqual(signals["large_files"][0]["path"], "app.ts")
        self.assertEqual(signals["single_file_symbols"][0]["symbol"], "orphanHelper")
        self.assertEqual(len(signals["todos"]), 1)
        self.assertEqual(len(signals["debug_prints"]), 1)

    def test_run_jobs_writes_reports_summary_and_latest_json(self) -> None:
        out_dir = self.tmp / "out"
        out_dir.mkdir()
        (self.repo.path / "README.md").write_text("# Demo\n", encoding="utf-8")

        with (
            patch.object(
                nightly,
                "call_lmstudio",
                return_value=("## Findings\n- [Local LLM] Remove stray console.log in app.ts\n- [Carbon/Opus] Redesign auth", {"prompt_tokens": 100, "total_tokens": 123}),
            ),
            patch.object(nightly, "run_cmd", return_value=subprocess.CompletedProcess([], 0, "", "")),
        ):
            r1 = nightly.run_digest_job(self.config, out_dir)
            r2 = nightly.run_docs_drift_job(self.repo, self.config, out_dir)
            r3 = nightly.run_dead_code_job(self.repo, self.config, out_dir)

        summary = nightly.write_summary(out_dir, "2026-12-23", self.config["model"], [r1, r2, r3], [], [])
        summary_text = summary.read_text(encoding="utf-8")
        self.assertTrue(Path(r1["path"]).is_file())
        self.assertTrue(Path(r2["path"]).is_file())
        self.assertTrue(Path(r3["path"]).is_file())
        self.assertIn("review-log-digest.md", summary_text)
        self.assertIn("oneTrickUI-docs-drift.md", summary_text)
        self.assertIn("oneTrickUI-dead-code.md", summary_text)
        self.assertIn("## Model Routing Tiers", summary_text)
        self.assertIn("## Local LLM Automation Candidates", summary_text)
        self.assertIn("Local LLM candidates:** 2", summary_text)
        self.assertIn("100 prompt tokens on final attempt, 0 retries", summary_text)
        self.assertIn("100 prompt tokens on final attempt, 0 retries", Path(r2["path"]).read_text())

    def test_call_lmstudio_sends_reasoning_and_thinking_controls(self) -> None:
        captured = {}

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"total_tokens": 42},
                }).encode("utf-8")

        def fake_urlopen(req, timeout=0):
            captured["payload"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResp()

        with patch.object(nightly.urllib.request, "urlopen", side_effect=fake_urlopen):
            text, usage, telemetry = nightly._call_configured_model(self.config, "sys", "usr")

        self.assertEqual(text, "ok")
        self.assertEqual(usage, {"total_tokens": 42})
        self.assertEqual(telemetry, {"prompt_chars": 6, "retry_count": 0})
        self.assertEqual(captured["payload"]["reasoning_effort"], "high")
        self.assertEqual(captured["payload"]["chat_template_kwargs"], {"enable_thinking": True})
        self.assertEqual(captured["payload"]["max_tokens"], 16384)
        self.assertEqual(captured["timeout"], 600)

    def test_should_skip_relpath_ignores_generated_files(self) -> None:
        self.assertTrue(nightly._should_skip_relpath("app/api/types.gen.ts"))
        self.assertTrue(nightly._should_skip_relpath("app/api/sdk.gen.ts"))
        self.assertTrue(nightly._should_skip_relpath("app/api/client/client.gen.ts"))
        self.assertTrue(nightly._should_skip_relpath("app/api/types.gen.tsx"))
        self.assertTrue(nightly._should_skip_relpath("app/api/types.gen.js"))
        self.assertFalse(nightly._should_skip_relpath("app/lib/metrics.ts"))

    def test_extract_local_llm_candidates_skips_noise_and_keeps_headings(self) -> None:
        report = self.tmp / "oneTrick-dead-code.md"
        report.write_text(
            "### Slice 1 — Delete unused helper\n"
            "- **Tier:** `[Local LLM]` — single-file edit\n"
            "- **Bottom line:** No `[Local LLM]` cleanup here\n"
            "- [ ] `[Local LLM]` Update README path\n",
            encoding="utf-8",
        )
        cands = nightly.extract_local_llm_candidates([
            {"repo": "oneTrick", "job": "dead-code", "path": str(report)},
        ])
        self.assertEqual(len(cands), 2)
        self.assertIn("Slice 1 — Delete unused helper", cands[0]["item"])
        self.assertIn("Update README path", cands[1]["item"])

    def test_extract_local_llm_candidates_keeps_tagged_headings_and_rejects_mixed_tiers(self) -> None:
        report = self.tmp / "Configs-docs-drift.md"
        long_item = "- [Local LLM] Update README.md " + "with the documented CLI flags. " * 10
        report.write_text(
            "### Document missing CLI flag — `[Local LLM]`\n"
            "- This is `[Luna/Helium]` rather than `[Local LLM]`.\n"
            + long_item + "\n",
            encoding="utf-8",
        )
        candidates = nightly.extract_local_llm_candidates([
            {"repo": "Configs", "job": "docs-drift", "path": str(report)},
        ])
        self.assertEqual([candidate["item"] for candidate in candidates], [
            "Document missing CLI flag — `[Local LLM]`",
            long_item.rstrip(),
        ])

    def test_run_prunes_expired_report_directories_after_publishing_summary(self) -> None:
        today = dt.date.today()
        nightly.REPORTS_DIR.mkdir(parents=True)
        expired = nightly.REPORTS_DIR / (today - dt.timedelta(days=14)).isoformat()
        boundary = nightly.REPORTS_DIR / (today - dt.timedelta(days=13)).isoformat()
        future = nightly.REPORTS_DIR / (today + dt.timedelta(days=1)).isoformat()
        unrelated = nightly.REPORTS_DIR / "archive"
        date_named_file = nightly.REPORTS_DIR / "2000-01-01"
        symlink = nightly.REPORTS_DIR / "2000-01-02"
        for directory in (expired, boundary, future, unrelated):
            directory.mkdir()
            (directory / "SUMMARY.md").write_text("saved report", encoding="utf-8")
        date_named_file.touch()
        symlink.symlink_to(unrelated, target_is_directory=True)

        with (
            patch.object(sys, "argv", ["nightly-audit", "--jobs", "docs-drift"]),
            patch.object(nightly, "load_config", return_value=self.config),
            patch.object(nightly, "select_repos", return_value=[]),
            patch.object(nightly, "list_lmstudio_models", return_value=[self.config["model"]]),
            patch.object(nightly, "ensure_model_loaded"),
        ):
            self.assertEqual(nightly.main(), 0)

        latest = json.loads(nightly.LATEST_FILE.read_text(encoding="utf-8"))
        self.assertTrue(Path(latest["summary_path"]).is_file())
        self.assertFalse(expired.exists())
        for retained in (boundary, future, unrelated, date_named_file, symlink):
            self.assertTrue(retained.exists(), retained)

    def test_lmstudio_unreachable_exits_zero_on_scheduled_run(self) -> None:
        with (
            patch.object(sys, "argv", ["nightly-audit"]),
            patch.object(nightly, "list_lmstudio_models", side_effect=OSError("connection refused")),
        ):
            self.assertEqual(nightly.main(), 0)


if __name__ == "__main__":
    unittest.main()
