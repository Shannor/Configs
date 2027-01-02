from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import sys
import unittest
from pathlib import Path

CONFIGS_REPO = Path(__file__).resolve().parents[2]
fp_loader = importlib.machinery.SourceFileLoader("factory_pickup", str(CONFIGS_REPO / "mac/bin/factory-pickup"))
fp_spec = importlib.util.spec_from_loader(fp_loader.name, fp_loader)
fp = importlib.util.module_from_spec(fp_spec)
sys.modules[fp_loader.name] = fp
fp_loader.exec_module(fp)


class FactoryPickupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = json.loads(json.dumps(fp.DEFAULT_CONFIG))

    def test_slugify_branch(self) -> None:
        self.assertEqual(
            fp.slugify_branch("OT-172", "feat(loadouts): add owner-only Merged Builds review view"),
            "feat/ot-172-add-owner-only-merged-builds-review",
        )
        self.assertEqual(
            fp.slugify_branch("OT-211", "refactor(cache): replace interface embedding"),
            "refactor/ot-211-replace-interface-embedding",
        )

    def test_select_candidate_respects_readiness_tags_priority_and_cap(self) -> None:
        snapshot = {
            "active": [{"id": "OT-162"}],
            "ready": [
                {
                    "id": "OT-166",
                    "subsystem": "UI",
                    "priority": "Normal",
                    "tags": ["handoff:agent-ready"],
                    "readiness": {"ready": True},
                },
                {
                    "id": "OT-172",
                    "subsystem": "UI",
                    "priority": "Major",
                    "tags": ["handoff:agent-ready"],
                    "readiness": {"ready": True},
                },
                {
                    "id": "OT-18",
                    "subsystem": "UI",
                    "priority": "Critical",
                    "tags": ["needs-more-detail"],
                    "readiness": {"ready": False},
                },
            ],
        }
        row, _ = fp.select_candidate(snapshot, {"attempts": {}}, self.config)
        self.assertIsNotNone(row)
        self.assertEqual(row["id"], "OT-172")

        # Already attempted is skipped unless forced.
        row, _ = fp.select_candidate(snapshot, {"attempts": {"OT-172": {"status": "opened_pr"}}}, self.config)
        self.assertEqual(row["id"], "OT-166")

        # Max active cap blocks pickup.
        capped = dict(snapshot, active=[{"id": "OT-162"}, {"id": "OT-199"}])
        row, reason = fp.select_candidate(capped, {"attempts": {}}, self.config)
        self.assertIsNone(row)
        self.assertIn("max active", reason)

        # Focus epics are excluded from the active cap count.
        with_epic = dict(snapshot, focus_epics=[{"id": "OT-162"}], active=[{"id": "OT-162"}, {"id": "OT-199"}])
        row, _ = fp.select_candidate(with_epic, {"attempts": {}}, self.config)
        self.assertIsNotNone(row)
        self.assertEqual(row["id"], "OT-172")

        # Explicit ticket must pass readiness gate unless forced.
        row, reason = fp.select_candidate(snapshot, {"attempts": {}}, self.config, explicit_ticket="OT-18")
        self.assertIsNone(row)
        self.assertIn("readiness gate", reason)
        row, reason = fp.select_candidate(snapshot, {"attempts": {}}, self.config, explicit_ticket="OT-18", force=True)
        self.assertIsNotNone(row)
        self.assertEqual(row["id"], "OT-18")
        row, reason = fp.select_candidate(snapshot, {"attempts": {}}, self.config, explicit_ticket="OT-999")
        self.assertIsNone(row)
        self.assertIn("not in factory-triage ready list", reason)

    def test_select_candidate_caps_active_tickets_per_project(self) -> None:
        cfg = json.loads(json.dumps(self.config))
        cfg["allow_subsystems"] = ["Backend", "UI", "Landing"]
        snapshot = {
            "active": [{"id": "OT-10"}, {"id": "OT-11"}],
            "ready": [
                {
                    "id": "OT-12",
                    "subsystem": "UI",
                    "priority": "Critical",
                    "tags": ["handoff:agent-ready"],
                    "readiness": {"ready": True},
                },
                {
                    "id": "13T-1",
                    "subsystem": "Landing",
                    "priority": "Normal",
                    "tags": ["handoff:agent-ready"],
                    "readiness": {"ready": True},
                },
            ],
        }
        row, _ = fp.select_candidate(snapshot, {"attempts": {}}, cfg)
        self.assertIsNotNone(row)
        self.assertEqual(row["id"], "13T-1")

        both_capped = dict(snapshot, active=[{"id": "OT-10"}, {"id": "OT-11"}, {"id": "13T-2"}, {"id": "13T-3"}])
        row, reason = fp.select_candidate(both_capped, {"attempts": {}}, cfg)
        self.assertIsNone(row)
        self.assertIn("13T (2/2)", reason)
        self.assertIn("OT (2/2)", reason)

    def test_jira_ticket_routes_repo_and_prompt(self) -> None:
        self.assertTrue(fp.is_jira_ticket("EX-850"))
        self.assertFalse(fp.is_jira_ticket("OT-173"))
        be_row = {"id": "EX-850", "subsystem": "Backend", "summary": "Fix disconnect"}
        ui_row = {"id": "EX-686", "subsystem": "UI", "summary": "Verify UX"}
        cfg = json.loads(json.dumps(self.config))
        cfg["eventx_repo_map"] = {
            "Backend": str(CONFIGS_REPO),
            "UI": str(CONFIGS_REPO),
        }
        self.assertEqual(fp.resolve_repo_path(be_row, cfg), CONFIGS_REPO)
        self.assertEqual(fp.resolve_repo_path(ui_row, cfg), CONFIGS_REPO)
        prompt = fp.build_agent_prompt(be_row, "fix/ex-850", CONFIGS_REPO, cfg)
        self.assertIn("/opt/homebrew/bin/jira issue view EX-850", prompt)
        self.assertIn("bb pr create", prompt)
        self.assertIn("master", prompt)

    def test_pick_next_agent_alternates_codex_and_agy(self) -> None:
        state: dict = {}
        self.assertEqual(fp.pick_next_agent(self.config, state), "codex")
        self.assertEqual(fp.pick_next_agent(self.config, state), "agy")
        self.assertEqual(fp.pick_next_agent(self.config, state), "codex")
        override = dict(self.config, agent="agy")
        self.assertEqual(fp.pick_next_agent(override, state), "agy")

    def test_select_candidate_counts_open_prs_and_skips_raw_ex_jira_active(self) -> None:
        snapshot = {
            "active": [
                {"id": "EX-272"},
                {"id": "EX-151"},
                {"id": "EX-33"},
                {"id": "EX-292"},
            ],
            "ready": [
                {"id": "EX-850", "subsystem": "Backend", "priority": "Normal", "tags": ["agent-ready"]},
            ],
        }
        # Raw EX Jira In Progress items don't block pickup on their own.
        row, _ = fp.select_candidate(snapshot, {"attempts": {}}, self.config, open_prs=[])
        self.assertIsNotNone(row)
        self.assertEqual(row["id"], "EX-850")

        # Two open non-draft EX PRs authored by us/bot DO cap EX at 2/2.
        open_prs = [
            {"key": "bitbucket:backend#651", "repo": "backend", "title": "EX-827: fix", "author": "Shannor Trotty", "is_draft": False},
            {"key": "bitbucket:webapp#426", "repo": "webapp", "title": "EX-4: fix", "author": "Shannor Agent", "is_draft": False},
            {"key": "bitbucket:backend#658", "repo": "backend", "title": "EX-497: draft", "author": "Shannor Trotty", "is_draft": True},
        ]
        row, reason = fp.select_candidate(snapshot, {"attempts": {}}, self.config, open_prs=open_prs)
        self.assertIsNone(row)
        self.assertIn("EX (2/2)", reason)

        # Draft PRs and partner PRs do not count toward the cap.
        partner_prs = [
            open_prs[0],
            open_prs[2],
            {"key": "bitbucket:backend#660", "repo": "backend", "title": "EX-999: partner", "author": "Partner Name", "is_draft": False},
        ]
        row, _ = fp.select_candidate(snapshot, {"attempts": {}}, self.config, open_prs=partner_prs)
        self.assertIsNotNone(row)
        self.assertEqual(row["id"], "EX-850")

        # Local skip_tickets blacklist skips tickets without mutating Jira.
        skipped_cfg = dict(self.config, skip_tickets=["EX-850"])
        row, reason = fp.select_candidate(snapshot, {"attempts": {}}, skipped_cfg, open_prs=partner_prs)
        self.assertIsNone(row)
        row, reason = fp.select_candidate(snapshot, {"attempts": {}}, skipped_cfg, explicit_ticket="EX-850", open_prs=partner_prs)
        self.assertIsNone(row)
        self.assertIn("skip_tickets", reason)

    def test_parse_agent_output_unwraps_agy_envelope(self) -> None:
        raw = '{"status":"SUCCESS","structured_output":{"status":"opened_pr","pr_url":"https://example.com/pr/1","branch":"feat/x","summary":"done"}}'
        parsed = fp.parse_agent_output("agy", raw)
        self.assertEqual(parsed["status"], "opened_pr")
        self.assertEqual(parsed["pr_url"], "https://example.com/pr/1")

        fallback = '{"status":"SUCCESS","response":"```json\\n{\\"status\\":\\"needs_human\\",\\"pr_url\\":\\"\\",\\"branch\\":\\"feat/y\\",\\"summary\\":\\"need input\\"}\\n```"}'
        parsed_fallback = fp.parse_agent_output("agy", fallback)
        self.assertEqual(parsed_fallback["status"], "needs_human")


if __name__ == "__main__":
    unittest.main()
