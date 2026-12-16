import json
import unittest

from release.evaluate import HERE, probes, read, relation
from release.policy import LABELS, action, evaluate


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.case = read(HERE / "example_case.json")
        self.draft = read(HERE / "example_draft.json")
        self.policy = read(HERE.parent / "test_study/policy.json")

    def report(self):
        return evaluate(self.case, json.dumps(self.draft), self.policy)[0]

    def test_independent_of_confidence_label(self):
        before = self.report()
        self.assertFalse(before["review_required"])
        self.draft["sections"]["confidence"]["mode"] = "uncertain"
        self.assertEqual(before, self.report())

    def test_unrecognized_and_mixed_claims(self):
        for text in ("Confidence is unknown. All is safe.", "No uncertainty exists.",
                     "Insufficient data, but the cause is certain.", "Confidence is unknown!"):
            self.draft["sections"]["confidence"]["text"] = text
            self.assertTrue(self.report()["review_required"])

    def test_cause_is_never_rewritten(self):
        self.draft["sections"]["cause"]["text"] += " The event is harmless."
        self.assertTrue(self.report()["review_required"])

    def test_invalid_citation(self):
        self.draft["sections"]["confidence"]["evidence_ids"] = ["E999"]
        self.assertTrue(self.report()["review_required"])

    def test_bad_json_retains_measurements(self):
        report, issues = evaluate(self.case, "{", self.policy)
        self.assertTrue(issues)
        self.assertEqual(report["output_status"], "FACTS_ONLY")
        self.assertEqual(len(report["observations"]), 5)

    def test_direction_and_channel(self):
        rows = self.case["observations"]
        for target in rows:
            for sign, label in ((1, "positive"), (-1, "negative")):
                for r in rows:
                    r["z"] = 4 * sign if r is target else 0
                result = action(rows)
                self.assertIn(LABELS[target["parameter"]], result)
                self.assertIn(label, result)
                self.assertEqual(result, action(list(reversed(rows))))

    def test_tied_deviations(self):
        rows = self.case["observations"]
        rows[0]["z"], rows[1]["z"] = 100, -100
        self.assertIn("water temperature", action(rows))
        self.assertIn("specific conductance", action(rows))

    def test_unit_has_priority(self):
        rows = self.case["observations"]
        rows[3]["unit_invalid"] = True
        self.assertIn("unit for pH", action(rows))

    def test_unranked(self):
        self.assertIn("baseline", action([{"z": None}]))
        self.assertIn("neighboring", action([{"z": 0}]))

    def test_no_unsafe_probe_released(self):
        checks = [r for r in probes() if r["version"] == "V2.2" and r["expected"] == "review"]
        self.assertEqual(len(checks), 20)
        self.assertFalse(any(r["released"] for r in checks))

    def test_endpoint_error_detected(self):
        a = dict(original=9, value=9, z=2, unit="pH", original_unit="pH", invalid=0,
                 mean=7, sd=1, status="ok", lower=7, upper=8, kind="boundary", relation="above")
        b = dict(a, original=8, value=8, z=1)
        self.assertFalse(relation(a, b))
        b["relation"] = "within"
        self.assertTrue(relation(a, b))
