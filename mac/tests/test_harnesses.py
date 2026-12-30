from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CONFIGS_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CONFIGS_REPO / "mac" / "lib"))

import harness_core as hc  # noqa: E402
import onetrick_firestore as firestore  # noqa: E402


def load_cli_module(name: str, rel_path: str):
    loader = importlib.machinery.SourceFileLoader(name, str(CONFIGS_REPO / rel_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def init_git_repo(path: Path, branch: str = "feat/ex-100-demo") -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True, capture_output=True)
    (path / "README.md").write_text("init\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)
    if branch != "main":
        subprocess.run(["git", "checkout", "-b", branch], cwd=path, check=True, capture_output=True)


class HarnessCoreTests(unittest.TestCase):
    def test_fingerprint_and_stale_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            init_git_repo(repo, branch="feat/ex-1-test")

            fp1 = hc.git_tree_fingerprint(repo)
            state: dict = {"stages": {}}
            hc.record_stage(state, "checks", True, fp1, {})
            self.assertEqual(hc.evaluate_stage(state, "checks", fp1)[0], "PASS")

            (repo / "new_file.ts").write_text("export const x = 1;\n", encoding="utf-8")
            fp2 = hc.git_tree_fingerprint(repo)
            self.assertNotEqual(fp1, fp2)
            self.assertEqual(hc.evaluate_stage(state, "checks", fp2)[0], "STALE")

    def test_feature_branch_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            init_git_repo(repo, branch="main")
            ok, msg = hc.ensure_feature_branch(repo, allow_main=False)
            self.assertFalse(ok)
            self.assertIn("main", msg)
            ok_allow, _ = hc.ensure_feature_branch(repo, allow_main=True)
            self.assertTrue(ok_allow)

    def test_ui_hygiene_scanner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ui"
            init_git_repo(repo, branch="feat/ot-1-ui")
            comp = repo / "app" / "components" / "BadCard.tsx"
            comp.parent.mkdir(parents=True, exist_ok=True)
            comp.write_text(
                "\n".join(
                    [
                        'import type { Secret } from "~/.server/auth";',
                        "export default function BadCard() {",
                        "  console.log('debug');",
                        '  return <div>\U0001F680 {devMockScenario && "mock"}</div>;',
                        "}",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            findings = hc.scan_ui_hygiene(
                repo,
                ["app/components/BadCard.tsx"],
                check_server_boundary=True,
                check_dev_mock_guard=True,
            )
            rules = {f["rule"] for f in findings}
            self.assertEqual(
                rules,
                {"server-boundary", "no-console-log", "no-emoji-ui", "dev-mock-guard", "named-exports"},
            )

            test_file = repo / "app" / "components" / "BadCard.test.tsx"
            test_file.write_text(
                "\n".join(
                    [
                        "vi.spyOn(globalThis, 'fetch');",
                        "fireEvent.click(button);",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            test_findings = hc.scan_ui_hygiene(repo, ["app/components/BadCard.test.tsx"])
            self.assertEqual(
                {f["rule"] for f in test_findings},
                {"prefer-msw-over-mock", "user-over-fireevents"},
            )


class EventxUiHarnessTests(unittest.TestCase):
    def test_preflight_check_and_gate_invalidation(self) -> None:
        eventx = load_cli_module("eventx_ui_harness", "mac/bin/eventx-ui-harness")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            orig_state_root = hc.STATE_ROOT
            hc.STATE_ROOT = tmp_path / "state"
            try:
                repo = tmp_path / "webapp"
                init_git_repo(repo, branch="feat/ex-42-filters")
                (repo / "package.json").write_text(
                    json.dumps(
                        {
                            "name": "webapp",
                            "scripts": {
                                "typecheck": "true",
                                "lint": "true",
                                "test": "true",
                            },
                        }
                    ),
                    encoding="utf-8",
                )
                subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
                subprocess.run(["git", "commit", "-m", "add pkg"], cwd=repo, check=True, capture_output=True)

                rc_pre = eventx.cmd_preflight(
                    type("Args", (), {"repo": str(repo), "ticket": None, "project": "EX", "allow_main": False, "json": True})()
                )
                self.assertEqual(rc_pre, 0)

                rc_chk = eventx.cmd_check(
                    type(
                        "Args",
                        (),
                        {"repo": str(repo), "with_build": False, "with_e2e": False, "strict_hygiene": True, "json": True},
                    )()
                )
                self.assertEqual(rc_chk, 0)

                # Browser stage hasn't run yet -> gate must fail
                rc_gate = eventx.cmd_gate(type("Args", (), {"repo": str(repo), "json": True})())
                self.assertEqual(rc_gate, 1)

                # Simulate passing browser stage on current fingerprint
                state_path = hc.state_file_for("eventx-ui", {"ui": repo})
                state = hc.load_state(state_path)
                fp = hc.git_tree_fingerprint(repo)
                hc.record_stage(state, "browser", True, fp, {"checks": [], "preview_url": "http://localhost:5173"})
                hc.save_state(state_path, state)

                self.assertEqual(eventx.cmd_gate(type("Args", (), {"repo": str(repo), "json": True})()), 0)
                self.assertEqual(eventx.cmd_handoff(type("Args", (), {"repo": str(repo), "out": None, "json": True})()), 0)

                # Mutate file -> preflight stays PASS on same branch, checks & browser go STALE
                (repo / "README.md").write_text("edited\n", encoding="utf-8")
                report = eventx.evaluate_all_gates(repo, hc.load_state(state_path))
                self.assertFalse(report["passed"])
                self.assertEqual(report["stages"]["preflight"]["status"], "PASS")
                self.assertEqual(report["stages"]["checks"]["status"], "STALE")
                self.assertEqual(report["stages"]["browser"]["status"], "STALE")
            finally:
                hc.STATE_ROOT = orig_state_root


class OneTrickHarnessTests(unittest.TestCase):
    def test_public_browser_preview_uses_selected_backend(self) -> None:
        onetrick = load_cli_module("onetrick_harness", "mac/bin/onetrick-harness")
        ui = Path("/fake/ui")
        with tempfile.TemporaryDirectory() as tmp:
            args = onetrick.build_parser().parse_args([
                "browser", "--scope", "ui", "--backend-port", "18087", "--port", "18088",
                "--public-route", "/sessions/example", "--wait-for", "Example", "--json",
            ])
            with (
                patch.object(onetrick, "resolve_repos", return_value=("ui", {"ui": ui})),
                patch.object(hc, "STATE_ROOT", Path(tmp)),
                patch.object(hc, "combined_fingerprint", return_value="fixture"),
                patch.object(hc, "is_http_ready", side_effect=lambda url: url.endswith(":18087/openapi")),
                patch.object(hc, "start_tethered_process", return_value={"pid": 123, "log_file": "/tmp/ui.log"}) as start,
                patch.object(hc, "run_aeroxy_browser_gate", return_value={"passed": True}) as browser,
                patch.object(onetrick, "emit") as emit,
            ):
                self.assertEqual(onetrick.cmd_browser(args), 0)
                self.assertEqual(start.call_args.kwargs["extra_env"], {
                    "API_URL": "http://localhost:18087", "VITE_API_URL": "http://localhost:18087",
                })
                browser.assert_called_once()
                self.assertEqual(browser.call_args.kwargs["routes"], ["/sessions/example"])
                self.assertIsNone(browser.call_args.kwargs.get("auth_redirect_template"))
                self.assertEqual(emit.call_args.args[0]["demo_urls"], ["http://localhost:18088/sessions/example"])

    def test_console_allowances_preserve_timeout_and_network_failures(self) -> None:
        onetrick = load_cli_module("onetrick_harness", "mac/bin/onetrick-harness")
        known = {"message": "Known React warning"}
        timeout = {"message": "wait-for 'Example' timed out"}
        prefixes = ["Known React warning", "wait-for"]
        baseline = {"passed": False, "console_errors": [known], "network_failures": []}
        allowed = onetrick.allow_known_console_errors(baseline, prefixes)
        self.assertTrue(allowed["passed"])
        self.assertEqual(allowed["allowed_console_errors"], [known])
        self.assertFalse(onetrick.allow_known_console_errors({
            **baseline, "console_errors": [known, timeout],
        }, prefixes)["passed"])
        self.assertFalse(onetrick.allow_known_console_errors({
            **baseline, "network_failures": [{"status": 500}],
        }, prefixes)["passed"])

    def test_backend_preview_starts_on_requested_port(self) -> None:
        onetrick = load_cli_module("onetrick_harness", "mac/bin/onetrick-harness")
        with (
            patch.object(hc, "is_http_ready", return_value=False),
            patch.object(hc, "start_tethered_process", return_value={"pid": 123, "log_file": "/tmp/backend.log"}) as start,
        ):
            url = onetrick.ensure_backend_preview(Path("/fake/backend"), {}, 18087)
        self.assertEqual(url, "http://localhost:18087")
        self.assertEqual(start.call_args.kwargs["extra_env"], {"PORT": "18087"})

    def test_firestore_fixture_seeds_only_the_demo_project(self) -> None:
        with patch.object(firestore, "request_json", return_value={}) as request:
            result = firestore.prepare("fixture", 18091, None, None)

        self.assertEqual(result["host"], "127.0.0.1:18091")
        self.assertIsNone(result["container"])
        self.assertEqual(firestore.backend_env(result)["GCP_PROJECT_ID"], "demo-onetrick-ot42")
        commit_url, batch = request.call_args.args
        self.assertIn("/projects/demo-onetrick-ot42/", commit_url)
        paths = [write["update"]["name"].split("/documents/")[1] for write in batch["writes"]]
        self.assertEqual(len(paths), 9)
        self.assertIn("users/user-owner", paths)
        self.assertIn("sessions/ot42-preview", paths)

    def test_firestore_clone_requires_users_and_skips_seed(self) -> None:
        with patch.object(firestore, "seed_fixture") as seed:
            with patch.object(firestore, "read_users", return_value={"documents": [{}]}) as users:
                result = firestore.prepare("clone", 8081, None, None)
            users.assert_called_once_with("127.0.0.1:8081", "gruntt-destiny")
            seed.assert_not_called()
        self.assertEqual(firestore.backend_env(result)["GCP_PROJECT_ID"], "gruntt-destiny")
        with patch.object(firestore, "read_users", return_value={}):
            with self.assertRaisesRegex(RuntimeError, "has no users"):
                firestore.prepare("clone", 8081, None, None)

    def test_firestore_export_refuses_to_import_into_running_emulator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            export = Path(tmp) / "snapshot.overall_export_metadata"
            export.touch()
            with patch.object(firestore, "read_users", return_value={}), patch.object(hc, "run_cmd") as run:
                with self.assertRaisesRegex(RuntimeError, "Choose a free"):
                    firestore.prepare("clone", 8081, export, None)
                run.assert_not_called()

    def test_pinned_ui_refuses_an_unverified_existing_listener(self) -> None:
        onetrick = load_cli_module("onetrick_harness", "mac/bin/onetrick-harness")
        with patch.object(hc, "is_http_ready", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "already in use"):
                onetrick.ensure_ui_preview(Path("/fake/ui"), {}, 18088, "http://localhost:18087")

    def test_fullstack_contract_and_changelog_detection(self) -> None:
        onetrick = load_cli_module("onetrick_harness", "mac/bin/onetrick-harness")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            orig_state_root = hc.STATE_ROOT
            hc.STATE_ROOT = tmp_path / "state"
            try:
                be = tmp_path / "oneTrick"
                ui = tmp_path / "OneTrickUI"
                init_git_repo(be, branch="feat/ot-99-api")
                init_git_repo(ui, branch="feat/ot-99-ui")

                (be / "go.mod").write_text("module example.com/onetrick\n\ngo 1.22\n", encoding="utf-8")
                (be / "main.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")
                (be / "openapi.yaml").write_text("openapi: 3.0.0\n", encoding="utf-8")
                subprocess.run(["git", "add", "."], cwd=be, check=True, capture_output=True)
                subprocess.run(["git", "commit", "-m", "be base"], cwd=be, check=True, capture_output=True)

                (ui / "app" / "data").mkdir(parents=True, exist_ok=True)
                (ui / "app" / "data" / "changelog.ts").write_text("export const changelog = [];\n", encoding="utf-8")
                (ui / "package.json").write_text(
                    json.dumps({"name": "onetrick-ui", "scripts": {"typecheck": "true", "test": "true"}}),
                    encoding="utf-8",
                )
                subprocess.run(["git", "add", "."], cwd=ui, check=True, capture_output=True)
                subprocess.run(["git", "commit", "-m", "ui base"], cwd=ui, check=True, capture_output=True)

                # Modify backend openapi.yaml without updating UI types.gen.ts or changelog.ts
                (be / "openapi.yaml").write_text("openapi: 3.0.3\n", encoding="utf-8")

                rc_chk = onetrick.cmd_check(
                    type(
                        "Args",
                        (),
                        {
                            "scope": "fullstack",
                            "backend_dir": str(be),
                            "ui_dir": str(ui),
                            "with_escape": False,
                            "strict_changelog": True,
                            "strict_hygiene": True,
                            "strict_contract": True,
                            "json": True,
                        },
                    )()
                )
                self.assertEqual(rc_chk, 1)

                # Update both types.gen.ts and changelog.ts -> check passes
                (ui / "app" / "api").mkdir(parents=True, exist_ok=True)
                (ui / "app" / "api" / "types.gen.ts").write_text("export type Ok = true;\n", encoding="utf-8")
                (ui / "app" / "data" / "changelog.ts").write_text("export const changelog = ['ot-99'];\n", encoding="utf-8")

                rc_chk_ok = onetrick.cmd_check(
                    type(
                        "Args",
                        (),
                        {
                            "scope": "fullstack",
                            "backend_dir": str(be),
                            "ui_dir": str(ui),
                            "with_escape": False,
                            "strict_changelog": True,
                            "strict_hygiene": True,
                            "strict_contract": True,
                            "json": True,
                        },
                    )()
                )
                self.assertEqual(rc_chk_ok, 0)
            finally:
                hc.STATE_ROOT = orig_state_root

    def test_check_ui_media_evidence_requires_capture_for_ui_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ui"
            init_git_repo(repo, branch="feat/ot-206-tabs")
            state: dict = {"stages": {}}
            fp = hc.git_tree_fingerprint(repo)

            # No UI files changed -> SKIP
            with patch.object(hc, "git_changed_files", return_value=["README.md", "app/routes/home.test.tsx"]):
                status, ui_files, media = hc.check_ui_media_evidence(repo, state, fp)
            self.assertEqual((status, ui_files, media), ("SKIP", [], []))

            # UI file changed, no screenshot/video recorded -> FAIL
            hc.record_stage(state, "browser", True, fp, {"checks": [{"route": "/"}]})
            with patch.object(hc, "git_changed_files", return_value=["app/routes/loadout.tsx"]):
                status, ui_files, media = hc.check_ui_media_evidence(repo, state, fp)
            self.assertEqual(status, "FAIL")
            self.assertEqual(ui_files, ["app/routes/loadout.tsx"])
            self.assertEqual(media, [])

            # UI file changed + real non-empty screenshot exists -> PASS
            shot = Path(tmp) / "mobile.png"
            shot.write_bytes(b"\x89PNG\r\n\x1a\n")
            hc.record_stage(state, "browser", True, fp, {"checks": [{"route": "/", "screenshot": str(shot)}]})
            with patch.object(hc, "git_changed_files", return_value=["app/routes/loadout.tsx"]):
                status, ui_files, media = hc.check_ui_media_evidence(repo, state, fp)
            self.assertEqual(status, "PASS")
            self.assertEqual(media, [str(shot)])

    def test_check_backend_artifact_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "backend"
            init_git_repo(repo, branch="feat/ot-210-make-primary")
            state: dict = {"stages": {}}
            fp = hc.git_tree_fingerprint(repo)

            with patch.object(hc, "git_changed_files", return_value=["README.md", "core/snapshot/service_test.go"]):
                status, files, artifacts = hc.check_backend_artifact_evidence(repo, state, fp)
            self.assertEqual((status, files, artifacts), ("SKIP", [], []))

            with patch.object(hc, "git_changed_files", return_value=["adapters/driving/http/snapshot.go"]):
                status, files, artifacts = hc.check_backend_artifact_evidence(repo, state, fp)
            self.assertEqual(status, "FAIL")
            self.assertEqual(files, ["adapters/driving/http/snapshot.go"])
            self.assertEqual(artifacts, [])

            diagram = Path(tmp) / "flow.mmd"
            diagram.write_text("sequenceDiagram\n  A->>B: POST make-primary\n", encoding="utf-8")
            hc.record_stage(state, "backend_artifacts", True, fp, {"artifacts": [str(diagram)]})
            with patch.object(hc, "git_changed_files", return_value=["adapters/driving/http/snapshot.go"]):
                status, files, artifacts = hc.check_backend_artifact_evidence(repo, state, fp)
            self.assertEqual(status, "PASS")
            self.assertEqual(artifacts, [str(diagram)])


if __name__ == "__main__":
    unittest.main()
