"""Clarify an isolated unsupported confidence statement without adding a cause."""

import re

from wqverify.common import canonical
from wqverify.verifier import parse, verify

from .local_explainer import assess_narrative
from .prompt_probe import probe_one
from .report import build_report


# Limit this correction to the no-cause sentence explicitly prescribed by the V2 prompt.
_V2_ABSTENTION = (
    "Insufficient event evidence to identify a cause. "
    "Look for field observations and instrument records."
)
_GENERIC_CONFIDENCE = re.compile(
    r"Further evidence is needed to determine the confidence level(?: of this event)?\.?",
    re.IGNORECASE,
)
_EVENT_CONFIDENCE = (
    "Event-level confidence is insufficient. "
    "Review field observations and instrument records for corroboration."
)


def assess_with_clarification(case, raw, policy):
    """Keep V2 decisions unless the only issue is the wording of an abstention."""
    state, issues = assess_narrative(case, raw, policy)
    if (len(issues) != 1 or issues[0]["code"] != "UNCLEAR_ABSTENTION"
            or issues[0]["field"] != "confidence"):
        return state, issues, False

    report = parse(state["text"])
    cause = report["sections"]["cause"]
    confidence = report["sections"]["confidence"]
    if (cause["mode"] != "insufficient" or cause["citations"]
            or " ".join(cause["text"].split()) != _V2_ABSTENTION
            or confidence["mode"] != "insufficient" or confidence["citations"]
            or not _GENERIC_CONFIDENCE.fullmatch(" ".join(confidence["text"].split()))):
        return state, issues, False

    confidence["text"] = _EVENT_CONFIDENCE
    clarified = canonical(report)
    if verify(clarified, case, policy):
        return state, issues, False

    candidate = {"text": clarified, "status": "AUTO_PASSED"}
    if build_report(case, candidate, policy=policy)["output_status"] != "MODEL_AUTO_PASSED":
        return state, issues, False
    return candidate, [], True


def generate_local_with_clarification(case, policy):
    if policy["ollama_url"].rstrip("/") != "http://127.0.0.1:11434":
        raise ValueError("Use the local Ollama endpoint")
    packet = probe_one(case, policy)
    candidate, _, clarified = assess_with_clarification(case, packet["raw"], policy)
    return build_report(case, candidate, policy=policy), clarified
