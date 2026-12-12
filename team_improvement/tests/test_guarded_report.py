import unittest

from guarded_report.report import build_report, render_text
from test_workflow import POL, case, enc, report


def _audit_fixture():
    sample = case()
    sample["kind"] = "real"
    sample["evidence"][0]["source_id"] = "synthetic-source"
    sample["rules"][0].update(rule_id="synthetic-boundary", source_id="synthetic-source")
    return sample


class GuardedReportTests(unittest.TestCase):
    def test_blocked_explanation_preserves_observations_and_suppresses_text(self):
        c = case()
        state = {"status": "NEEDS_REVIEW", "text": "Unsubstantiated diagnosis"}
        actual = build_report(c, state, policy=POL)
        self.assertEqual(actual["output_status"], "FACTS_ONLY")
        self.assertTrue(actual["review_required"])
        self.assertIsNone(actual["sections"])
        self.assertEqual(len(actual["observations"]), 5)
        self.assertEqual(actual["detector"], c["detector"])
        ph = actual["observations"][3]
        self.assertEqual((ph["parameter"], ph["value"], ph["unit"]), ("pH", 7.5, "pH"))
        ref = ph["references"][0]
        self.assertEqual(ref["relation"], "within")
        self.assertEqual((ref["source_id"], ref["chunk_id"]), ("DEMO_DOCUMENT", "D1"))
        self.assertIn("fictional lab sample", render_text(actual))
        self.assertNotIn(state["text"], render_text(actual))

    def test_model_explanation_requires_recheck(self):
        c = case()
        draft = report(c)
        state = {"status": "AUTO_PASSED", "text": enc(draft)}
        self.assertEqual(build_report(c, state, policy=POL)["sections"], draft["sections"])
        self.assertIsNone(build_report(c, state)["sections"])
        draft["obs"][3]["refs"][0]["relation"] = "outside"
        state["text"] = enc(draft)
        self.assertIsNone(build_report(c, state, policy=POL)["sections"])

    def test_removing_reference_keeps_measurement_and_exposes_insufficiency(self):
        c = case()
        c["evidence"] = []
        c["rules"] = []
        actual = build_report(c)
        ph = actual["observations"][3]
        self.assertEqual(ph["value"], c["observations"][3]["value"])
        self.assertEqual(ph["reference_status"], "NO_APPLICABLE_REFERENCE")
        self.assertEqual(ph["references"], [])

    def test_incompatible_unit_and_missing_detector_are_explicit(self):
        c = case()
        c["observations"][3].update(unit="mg/L", unit_invalid=True, z=None)
        c["detector"] = {"score": None, "threshold": None, "severity": None}
        actual = build_report(c)
        ph = actual["observations"][3]
        self.assertEqual(ph["reference_status"], "INCOMPATIBLE_UNIT")
        self.assertEqual(ph["unit"], "mg/L")
        self.assertIsNone(ph["z"])
        self.assertEqual(actual["detector"], c["detector"])
        self.assertIn("score: unavailable", render_text(actual))

    def test_decimal_conversion_uses_open_upper_bound_exactly(self):
        c = case()
        row = c["observations"][1]
        row.update(unit="mS/cm", value=1.001, mean=1.0, std=0.01, z=0.1)
        c["evidence"][0]["text"] = "Synthetic reference with open upper boundary of 1001 uS/cm."
        c["rules"][0].update(parameter=row["parameter"], unit="uS/cm", lower=900, upper=1001,
                             upper_closed=False, exact_quote="open upper boundary of 1001 uS/cm")
        self.assertEqual(build_report(c)["observations"][1]["references"][0]["relation"], "above")
        state = {"status": "AUTO_PASSED", "text": enc(report(c))}
        self.assertIsNone(build_report(c, state, policy=POL)["sections"])
        row.update(unit="uS/cm", value=1001, mean=1000, std=10)
        self.assertEqual(build_report(c)["observations"][1]["references"][0]["relation"], "above")

    def test_narrative_cannot_claim_an_existing_score_is_missing(self):
        from guarded_report.local_explainer import assess_narrative
        from test_grounded import candidate

        c = case()
        draft = candidate()
        draft["relations"]["DEMO_RANGE"] = "above"
        draft["sections"]["severity"] = {
            "mode": "insufficient", "text": "Detector score unavailable.", "evidence_ids": []
        }
        draft["sections"]["actions"]["text"] = "Adjust the treatment system."
        state, issues = assess_narrative(c, enc(draft), POL)
        self.assertFalse(issues)
        actual = build_report(c, state, policy=POL)
        self.assertEqual(actual["sections"]["severity"]["mode"], "statistical")
        self.assertEqual(actual["sections"]["actions"]["text"],
                         "Review field and instrument records and compare adjacent readings.")
        self.assertEqual(actual["observations"][3]["references"][0]["relation"], "within")

    def test_bounded_fields_do_not_hide_bad_model_cause(self):
        from guarded_report.local_explainer import assess_narrative
        from test_grounded import candidate

        c = case()
        draft = candidate()
        draft["sections"]["cause"]["text"] = "This was definitely caused by industry."
        state, issues = assess_narrative(c, enc(draft), POL)
        self.assertIn("UNPARSED_KEY_PROSE", {issue["code"] for issue in issues})
        self.assertEqual(build_report(c, state, policy=POL)["output_status"], "FACTS_ONLY")

    def test_batch_audit_detects_reading_and_evidence_changes(self):
        from guarded_report.batch_checks import audit_report

        c = _audit_fixture()
        actual = build_report(c)
        self.assertEqual(audit_report(c, actual), [])
        actual["observations"][3]["references"][0]["relation"] = "above"
        self.assertTrue(audit_report(c, actual))
        actual = build_report(c)
        actual["observations"][3]["value"] = 9.1
        self.assertTrue(audit_report(c, actual))

    def test_batch_audit_rejects_blocked_model_content(self):
        from guarded_report.batch_checks import audit_report

        c = _audit_fixture()
        actual = build_report(c)
        actual["sections"] = {"cause": {"text": "The model guessed a specific cause."}}
        self.assertTrue(audit_report(c, actual))
