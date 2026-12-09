"""Ensure the published model experiment can be reproduced from first responses."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ArchivedDraftTest(unittest.TestCase):
    def test_reproduce_recorded_draft_results(self):
        raw = subprocess.check_output([sys.executable, str(ROOT / "tools/replay_draft_sample.py")], cwd=ROOT)
        actual = json.loads(raw)
        expected = json.loads((ROOT / "artifacts/draft-sample-results.json").read_text(encoding="utf-8"))
        self.assertEqual(actual, expected)
        self.assertEqual(actual["sample_count"], 5)
        self.assertEqual([actual["runs"][v]["validated"] for v in ("v1", "v2")], [3, 5])
