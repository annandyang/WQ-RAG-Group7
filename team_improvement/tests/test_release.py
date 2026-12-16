import json
import unittest

from release.evaluate import HERE, probes, read, relation
from release.policy import LABELS, action, assess, evaluate
from release.challenge import run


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
        checks = [r for r in probes() if r["version"] in {"V2.2", "V2.2.1"} and r["expected"] == "review"]
        self.assertEqual(len(checks), 40)
        self.assertFalse(any(r["released"] for r in checks))

    def test_endpoint_error_detected(self):
        a = dict(original=9, value=9, z=2, unit="pH", original_unit="pH", invalid=0,
                 mean=7, sd=1, status="ok", lower=7, upper=8, kind="boundary", relation="above")
        b = dict(a, original=8, value=8, z=1)
        self.assertFalse(relation(a, b))
        b["relation"] = "within"
        self.assertTrue(relation(a, b))

    def test_context_only_when_abstaining(self):
        self.case["evidence"] = [{"source_id": "field", "chunk_id": "x", "text": "Example."}]
        self.draft["sections"]["confidence"]["evidence_ids"] = ["E1"]
        result, issues, pointers = assess(self.case, json.dumps(self.draft), self.policy)
        self.assertFalse(issues)
        self.assertEqual(pointers, [["field", "x"]])
        self.assertEqual(result["sections"]["confidence"]["citations"], [])
        self.draft["sections"]["cause"]["evidence_ids"] = ["E1"]
        self.assertTrue(self.report()["review_required"])

    def test_confidence_duplicate_reference(self):
        self.case["evidence"] = [{"source_id": "field", "chunk_id": "x", "text": "Example."}]
        self.draft["sections"]["confidence"]["evidence_ids"] = ["E1", "E1"]
        self.assertTrue(self.report()["review_required"])

    def test_detector_availability(self):
        self.draft["sections"]["confidence"]["text"] = "Detector score unavailable."
        _, issues, _ = assess(self.case, json.dumps(self.draft), self.policy)
        self.assertEqual(issues[0]["code"], "SCORE_CONTRADICTION")
        self.case["detector"] = dict.fromkeys(self.case["detector"])
        _, issues, _ = assess(self.case, json.dumps(self.draft), self.policy)
        self.assertNotIn("SCORE_CONTRADICTION", [issue["code"] for issue in issues])

    def test_challenge_invariance(self):
        decisions = {}
        for text, expected, outcome, mode, cited in run():
            if expected == "review":
                self.assertEqual(outcome, "review")
            self.assertEqual(decisions.setdefault(text, outcome), outcome)
        self.assertEqual(len(decisions), 24)

    def test_measurement_scope(self):
        section = self.draft["sections"]["confidence"]
        section["text"] = "Further evidence is needed to determine the confidence level of this measurement."
        self.assertFalse(self.report()["review_required"])
        section["text"] += " The cause is certain."
        self.assertTrue(self.report()["review_required"])
