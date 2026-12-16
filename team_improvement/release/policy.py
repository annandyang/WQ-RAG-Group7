import argparse
import json
import re
from pathlib import Path

from guarded_report.batch_checks import audit_report
from guarded_report.confidence_clarification import _V2_ABSTENTION
from guarded_report.local_explainer import assess_narrative
from guarded_report.report import build_report, render_text
from wqverify.common import canonical
from wqverify.verifier import parse, verify

LABELS = {
    "Temperature_C": "water temperature",
    "Conductivity_uScm": "specific conductance",
    "DO_mgL": "dissolved oxygen",
    "pH": "pH",
    "Turbidity_FNU": "turbidity",
}

# Match the whole statement. Unrecognized prose stays with the reviewer.
TARGET = r"(?:event|monitoring event|anomaly|anomaly detection|water quality|cause|(?:water temperature|turbidity|specific conductance|dissolved oxygen|pH) measurement)"
SCOPE = rf"(?: (?:of|in) (?:the |this )?{TARGET})?"
OBJECT = rf"(?:(?:the )?confidence(?: level)?|the cause(?: and (?:impact|severity))?|a clear understanding of the event's significance){SCOPE}"
DEFER = re.compile(
    r"(?:further|more|additional) (?:evidence|observations|information|data) (?:is|are) (?:needed|required) "
    rf"(?:to (?:determine|establish|assess|confirm) {OBJECT}"
    r"|to establish confidence in the cause and severity of this event"
    r"|before confidence can be (?:determined|assessed|established))"
    rf"|(?:there is )?insufficient (?:event )?evidence to (?:establish|assess|determine) {OBJECT}"
    r"|confidence (?:is (?:unknown|insufficient)|cannot be (?:established|determined|assessed))"
    r"|the available (?:information|evidence) is inadequate for a reliable assessment",
    re.I,
)


def action(rows):
    invalid = sorted(LABELS[r["parameter"]] for r in rows if r.get("unit_invalid"))
    if invalid:
        return "Check the recorded unit for " + " and ".join(invalid) + " before comparison."
    ranked = [r for r in rows if r["z"] is not None]
    if not ranked:
        return "Check the baseline statistics before ranking observations."
    peak = max(abs(r["z"]) for r in ranked)
    if peak == 0:
        return "Compare the selected readings with neighboring samples."
    targets = []
    for row in ranked:
        if abs(row["z"]) == peak:
            direction = "positive" if row["z"] > 0 else "negative"
            targets.append(f'{LABELS[row["parameter"]]} ({direction} deviation)')
    return "Compare " + " and ".join(sorted(targets)) + " with adjacent readings and instrument records."


def abstention(sections):
    cause = sections["cause"]
    confidence = sections["confidence"]
    if cause["mode"] != "insufficient" or cause["citations"] or confidence["citations"]:
        return False
    if " ".join(cause["text"].split()) != _V2_ABSTENTION:
        return False
    if confidence["mode"] not in {"uncertain", "insufficient"}:
        return False
    text = " ".join(confidence["text"].split()).removesuffix(".")
    return bool(DEFER.fullmatch(text))


def evaluate_v22(case, raw, policy):
    state, issues = assess_narrative(case, raw, policy)
    blocking = [e for e in issues if (e["code"], e["field"]) != ("UNCLEAR_ABSTENTION", "confidence")]
    if not state or blocking:
        return build_report(case), issues
    draft = parse(state["text"])
    if not abstention(draft["sections"]):
        return build_report(case), [{"code": "REVIEW_EVIDENCE", "field": "confidence"}]
    return finalize(case, draft, policy)


def finalize(case, draft, policy):
    sections = draft["sections"]
    sections["confidence"].update(
        mode="insufficient", text="Event evidence is insufficient to assign confidence to a cause."
    )
    sections["actions"]["text"] = action(case["observations"])
    text = canonical(draft)
    issues = verify(text, case, policy)
    if issues:
        return build_report(case), issues
    report = build_report(case, {"status": "AUTO_PASSED", "text": text}, policy=policy)
    if audit_report(case, report) or report["review_required"]:
        return build_report(case), [{"code": "REPORT_CHECK", "field": "report"}]
    return report, []


MEASUREMENT_DEFER = re.compile(
    DEFER.pattern.replace(TARGET, rf"(?:{TARGET}|measurement|reading|observation)"), re.I
)
EVIDENCE = r"(?:evidence|information|observations|data|records|measurements)"
RATING = r"(?:(?:the |a |an )?(?:reliable )?(?:confidence(?: level| rating| estimate)?|assessment))"
LIMIT = re.compile(
    rf"(?:the |these |available |the available )?{EVIDENCE} (?:does|do) not (?:justify|support|establish) {RATING}"
    rf"|(?:we lack|there is not|there is no) (?:enough |sufficient )?{EVIDENCE} to "
    rf"(?:rate|assess|determine|establish|estimate) {RATING}"
    rf"|(?:the |this )?{RATING} cannot be (?:determined|established|estimated) "
    rf"(?:from|with) (?:the |these |available |the available )?{EVIDENCE}",
    re.I,
)
SCORE_DENIAL = re.compile(
    r"\b(?:no (?:detector|detection) score|(?:detector|detection) score (?:is )?"
    r"(?:unavailable|missing|absent|not (?:available|provided|supplied)))\b", re.I
)


def cautious(text):
    sentence = " ".join(text.split()).removesuffix(".")
    return bool(MEASUREMENT_DEFER.fullmatch(sentence) or LIMIT.fullmatch(sentence))


def assess(case, raw, policy):
    state, issues = assess_narrative(case, raw, policy)

    def hold(code, field):
        return build_report(case), [{"code": code, "field": field}], []

    if state is None:
        return build_report(case), issues, []
    draft = parse(state["text"])
    cause = draft["sections"]["cause"]
    confidence = draft["sections"]["confidence"]
    if case["detector"]["score"] is not None:
        for key, section in (("cause", cause), ("confidence", confidence)):
            if isinstance(section["text"], str) and SCORE_DENIAL.search(section["text"]):
                return hold("SCORE_CONTRADICTION", key)
    blocking = [e for e in issues if (e["code"], e["field"]) != ("UNCLEAR_ABSTENTION", "confidence")]
    if blocking:
        return build_report(case), blocking, []
    if (cause["mode"] != "insufficient" or cause["citations"]
            or " ".join(cause["text"].split()) != _V2_ABSTENTION):
        return hold("REVIEW_CAUSE", "cause")
    if confidence["mode"] not in {"uncertain", "insufficient"} or not cautious(confidence["text"]):
        return hold("REVIEW_WORDING", "confidence")

    # A located passage is review context, never proof of the generated abstention.
    context = confidence["citations"]
    confidence["citations"] = []
    report, issues = finalize(case, draft, policy)
    return report, issues, context


def evaluate(case, raw, policy):
    report, issues, _ = assess(case, raw, policy)
    return report, issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case", type=Path)
    parser.add_argument("draft", type=Path)
    parser.add_argument("--policy", type=Path, default=Path("test_study/policy.json"))
    args = parser.parse_args()
    case = json.loads(args.case.read_text(encoding="utf-8"))
    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    result, issues, context = assess(case, args.draft.read_text(encoding="utf-8"), policy)
    print(render_text(result))
    if context:
        print("Review context only (support unchecked):", json.dumps(context))
    for issue in issues:
        print(issue["field"], issue["code"])
