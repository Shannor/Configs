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


if __name__ == "__main__":
    unittest.main()
