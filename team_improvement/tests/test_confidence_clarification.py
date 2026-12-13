import unittest

from guarded_report.confidence_clarification import assess_with_clarification
from guarded_report.local_explainer import assess_narrative
from guarded_report.report import build_report
from test_grounded import candidate
from test_workflow import POL, case, enc
from wqverify.verifier import parse


def abstaining_draft():
    draft = candidate()
    draft["sections"]["cause"] = {
        "mode": "insufficient",
        "text": "Insufficient event evidence to identify a cause. Look for field observations and instrument records.",
        "evidence_ids": [],
    }
    draft["sections"]["confidence"] = {
        "mode": "insufficient",
        "text": "Further evidence is needed to determine the confidence level.",
        "evidence_ids": [],
    }
    return draft


class ConfidenceClarificationTests(unittest.TestCase):
    def test_fix_only_changes_confidence_wording_and_rechecks(self):
        c = case()
        raw = enc(abstaining_draft())
        previous, issues = assess_narrative(c, raw, POL)
        self.assertEqual([(i["code"], i["field"]) for i in issues],
                         [("UNCLEAR_ABSTENTION", "confidence")])
        state, problems, changed = assess_with_clarification(c, raw, POL)
        self.assertTrue(changed)
        self.assertFalse(problems)
        self.assertEqual(build_report(c, state, policy=POL)["output_status"], "MODEL_AUTO_PASSED")
        before, after = parse(previous["text"]), parse(state["text"])
        self.assertIn("field observations", after["sections"]["confidence"]["text"])
        before["sections"]["confidence"]["text"] = after["sections"]["confidence"]["text"]
        self.assertEqual(before, after)

    def test_other_quality_issue_blocks_clarification(self):
        c = case()
        draft = abstaining_draft()
        draft["sections"]["cause"]["text"] = "Insufficient evidence but the event is definitely caused by industry."
        state, issues, changed = assess_with_clarification(c, enc(draft), POL)
        self.assertFalse(changed)
        self.assertIn("UNPARSED_KEY_PROSE", {issue["code"] for issue in issues})
        self.assertEqual(build_report(c, state, policy=POL)["output_status"], "FACTS_ONLY")

    def test_hypothesis_and_linked_confidence_keep_original_decision(self):
        c = case()
        hypothesis = abstaining_draft()
        hypothesis["sections"]["cause"] = candidate()["sections"]["cause"]
        linked = abstaining_draft()
        linked["sections"]["confidence"]["evidence_ids"] = ["E1"]
        for raw in (enc(hypothesis), enc(linked)):
            with self.subTest(raw=raw):
                previous, expected_issues = assess_narrative(c, raw, POL)
                state, issues, changed = assess_with_clarification(c, raw, POL)
                self.assertFalse(changed)
                self.assertEqual((state, issues), (previous, expected_issues))
                self.assertEqual(build_report(c, state, policy=POL)["output_status"], "FACTS_ONLY")

    def test_an_already_valid_report_is_unchanged(self):
        c = case()
        raw = enc(candidate())
        previous, expected_issues = assess_narrative(c, raw, POL)
        state, issues, changed = assess_with_clarification(c, raw, POL)
        self.assertFalse(changed)
        self.assertEqual((state, issues), (previous, expected_issues))
        self.assertFalse(issues)

    def test_does_not_unblock_conclusions_hidden_in_prose(self):
        c = case()
        for name, text in (
            ("cause", "Unknown mechanism. Fertilizer triggered the event."),
            ("confidence", "The water is safe and requires no further action."),
        ):
            with self.subTest(section=name):
                draft = abstaining_draft()
                draft["sections"][name]["text"] = text
                raw = enc(draft)
                previous, expected_issues = assess_narrative(c, raw, POL)
                self.assertEqual([(i["code"], i["field"]) for i in expected_issues],
                                 [("UNCLEAR_ABSTENTION", "confidence")])
                state, issues, changed = assess_with_clarification(c, raw, POL)
                self.assertFalse(changed)
                self.assertEqual((state, issues), (previous, expected_issues))
                self.assertEqual(build_report(c, state, policy=POL)["output_status"], "FACTS_ONLY")
