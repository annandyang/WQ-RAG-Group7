import copy
import json
import unittest

from test_workflow import POL, TEMPLATE, case
from wqverify.grounded import complete_report, draft_prompt
from wqverify.pipeline import run_four
from wqverify.verifier import verify


def candidate():
    return {
        "relations": {"DEMO_RANGE": "within"},
        "sections": {
            "cause": {"mode": "hypothesis", "text": "A measurement effect may be relevant.", "evidence_ids": ["E1"]},
            "severity": {"mode": "statistical", "text": "The reading shows statistical deviation.", "evidence_ids": []},
            "regulatory": {"mode": "reference_only", "text": "The descriptive reference has a limited scope.", "evidence_ids": []},
            "actions": {"mode": "recommendation", "text": "Inspect the monitoring equipment.", "evidence_ids": []},
            "confidence": {"mode": "uncertain", "text": "Additional field evidence is needed.", "evidence_ids": []},
        },
    }


class GroundedTests(unittest.TestCase):
    def test_anchors_and_exact_evidence_survive_render(self):
        c = case()
        before = copy.deepcopy(c)
        rendered = complete_report(json.dumps(candidate()), c)
        d = json.loads(rendered)
        self.assertEqual(c, before)
        self.assertEqual(d["obs"][3]["v"], 7.5)
        self.assertEqual(d["sections"]["cause"]["citations"], [["DEMO_DOCUMENT", "D1"]])
        self.assertFalse(verify(rendered, c, POL))
        self.assertIn("E1", draft_prompt(c))

    def test_unknown_evidence_is_rejected_and_not_dropped(self):
        proposal = candidate()
        proposal["sections"]["cause"]["evidence_ids"] = ["E100"]
        with self.assertRaisesRegex(ValueError, "Unknown evidence"):
            complete_report(json.dumps(proposal), case())

    def test_wrong_relation_is_measured_and_repair_budget_stays_one(self):
        proposal = candidate()
        proposal["relations"]["DEMO_RANGE"] = "above"
        replies = iter([json.dumps(proposal), json.dumps(candidate())])
        raw = []
        def structured(prompt):
            answer = next(replies)
            raw.append(answer)
            return {"text": answer}
        output = run_four(case(), lambda _: {"text": "Original baseline"}, TEMPLATE,
                          dict(POL, structured_generation="evidence_aliases_v1"), generate_structured=structured)
        self.assertEqual(output["versions"]["facts"]["text"], output["versions"]["check"]["text"])
        self.assertEqual(output["versions"]["check"]["status"], "NEEDS_REVIEW")
        self.assertEqual(output["versions"]["repair"]["status"], "AUTO_PASSED")
        self.assertEqual([c["kind"] for c in output["calls"]], ["original","initial","repair"])
        self.assertEqual([c["raw_response"] for c in output["calls"][1:]], raw)
        self.assertIn("INTERVAL", {i["code"] for i in output["initial_issues"]})
