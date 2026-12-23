from __future__ import annotations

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
loader = importlib.machinery.SourceFileLoader("local_task_loop", str(CONFIGS_REPO / "mac/bin/local-task-loop"))
spec = importlib.util.spec_from_loader(loader.name, loader)
loop = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = loop
loader.exec_module(loop)


class LocalTaskLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.wt = self.tmp / "wt"
        self.wt.mkdir()
        self.enterContext(patch.object(loop, "log"))

    def test_apply_edits_replaces_exact_match_and_blocks_escape(self) -> None:
        target = self.wt / "a.ts"
        target.write_text("console.log('hi');\nexport const x = 1;\n", encoding="utf-8")

        changed = loop.apply_edits(self.wt, [{"path": "a.ts", "target": "console.log('hi');\n", "replacement": ""}])
        self.assertEqual(changed, ["a.ts"])
        self.assertEqual(target.read_text(encoding="utf-8"), "export const x = 1;\n")

        with self.assertRaises(ValueError):
            loop.apply_edits(self.wt, [{"path": "../escape.ts", "target": "a", "replacement": "b"}])

    def test_run_plan_retries_with_fresh_context_then_checkpoints(self) -> None:
        f = self.wt / "app.ts"
        f.write_text("const a = 'bad';\n", encoding="utf-8")
        plan_path = self.tmp / "plan.json"
        plan_path.write_text(
            json.dumps({
                "worktree": str(self.wt),
                "max_retries": 2,
                "tasks": [
                    {
                        "id": "fix-a",
                        "title": "Fix constant a",
                        "files": ["app.ts"],
                        "check": "grep -q good app.ts",
                        "status": "pending",
                    }
                ],
            }),
            encoding="utf-8",
        )

        responses = [
            (json.dumps({"summary": "first try", "edits": [{"path": "app.ts", "target": "bad", "replacement": "still_bad"}]}), {"total_tokens": 50}),
            (json.dumps({"summary": "second try", "edits": [{"path": "app.ts", "target": "still_bad", "replacement": "good"}]}), {"total_tokens": 60}),
        ]
        with (
            patch.object(loop, "list_models", return_value=["qwen/qwen4-35b-a3b"]),
            patch.object(loop, "call_lmstudio", side_effect=responses) as model,
        ):
            rc = loop.run_plan(plan_path)

        self.assertEqual(rc, 0)
        self.assertEqual(model.call_count, 2)
        self.assertIn("Latest Failure Output", model.call_args_list[1].args[3])
        saved = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["tasks"][0]["status"], "done")
        self.assertEqual(saved["tasks"][0]["attempts"], 2)
        self.assertEqual(f.read_text(encoding="utf-8"), "const a = 'good';\n")


if __name__ == "__main__":
    unittest.main()
