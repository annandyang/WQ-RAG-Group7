"""Check that passing representatives do not grant a pass to other members."""

import tempfile
import unittest
from pathlib import Path

from guarded_report.window_check import summarize


class WindowGroupCounts(unittest.TestCase):
    def test_blocked_and_unrun_windows_keep_group_status_separate(self):
        cases = [
            {"case_id": "A-W001", "group_id": "A", "station_id": "site"},
            {"case_id": "B-W001", "group_id": "B", "station_id": "site"},
        ]
        representative_results = [
            {"case_id": key, "output_status": "MODEL_AUTO_PASSED"} for key in ("A", "B", "C")
        ]
        result = {"metrics": {"case_id": "A-W001", "station_id": "site", "status": "FACTS_ONLY",
                              "fact_audit_issues": [], "done_reason": "stop",
                              "request_failed": None, "cause_mode": None, "issues": ["TEXT/cause"]}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "outputs.jsonl"
            path.touch()
            aggregate = summarize([result], cases, {"model_digest": "test"}, representative_results,
                                  {"scope": "test"}, path)
        self.assertEqual([row["all_members_passed"] for row in aggregate["groups"]],
                         [False, None, True])
        self.assertEqual(aggregate["combined_with_prior_21"], {"attempted": 4, "auto_passed": 3})
        self.assertEqual(aggregate["groups_with_nonrepresentatives_blocked"], 1)
