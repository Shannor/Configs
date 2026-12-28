from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path

CONFIGS_REPO = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("pr_size_check", str(CONFIGS_REPO / "mac/bin/pr-size-check"))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = mod
loader.exec_module(mod)


class PrSizeCheckTests(unittest.TestCase):
    def test_is_test_or_generated_filters_non_production_files(self) -> None:
        self.assertTrue(mod.is_test_or_generated("pkg/foo_test.go"))
        self.assertTrue(mod.is_test_or_generated("app/routes/home.test.tsx"))
        self.assertTrue(mod.is_test_or_generated("app/api/types.gen.ts"))
        self.assertTrue(mod.is_test_or_generated("app/data/changelog.ts"))
        self.assertFalse(mod.is_test_or_generated("app/routes/home.tsx"))
        self.assertFalse(mod.is_test_or_generated("core/service/loadout.go"))

    def test_parse_numstat_separates_source_and_tests(self) -> None:
        numstat = "\n".join([
            "120\t30\tapp/routes/home.tsx",
            "200\t10\tapp/routes/home.test.tsx",
            "50\t0\tapp/api/types.gen.ts",
        ])
        st = mod.parse_numstat(numstat)
        self.assertEqual(st["files"], 3)
        self.assertEqual(st["lines"], 410)
        self.assertEqual(st["src_files"], 1)
        self.assertEqual(st["src_lines"], 150)

    def test_evaluate_size_verdicts(self) -> None:
        th = dict(mod.DEFAULT_THRESHOLDS)
        self.assertEqual(mod.evaluate_size({"src_files": 3, "src_lines": 120}, th)[0], "OK")
        self.assertEqual(mod.evaluate_size({"src_files": 7, "src_lines": 200}, th)[0], "WARN")
        self.assertEqual(mod.evaluate_size({"src_files": 3, "src_lines": 400}, th)[0], "WARN")
        self.assertEqual(mod.evaluate_size({"src_files": 12, "src_lines": 200}, th)[0], "SPLIT")
        self.assertEqual(mod.evaluate_size({"src_files": 4, "src_lines": 900}, th)[0], "SPLIT")

    def test_derive_thresholds_from_cohorts(self) -> None:
        cohorts = {
            "p3_not_approved": {"count": 15, "src_files_median": 12.0, "src_lines_median": 969.0},
            "p3_approved": {"count": 17, "src_files_p90": 6, "src_lines_p90": 280},
        }
        th = mod.derive_thresholds(cohorts)
        self.assertEqual(th["warn_src_files"], 6)
        self.assertEqual(th["warn_src_lines"], 300)
        self.assertEqual(th["split_src_files"], 9)
        self.assertEqual(th["split_src_lines"], 600)


if __name__ == "__main__":
    unittest.main()
