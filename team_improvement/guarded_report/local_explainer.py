"""Generate narrative with the local model and supply exact relations from the facts."""

from wqverify.common import canonical
from wqverify.grounded import complete_report
from wqverify.verifier import parse, verify

from .prompt_probe import probe_one
from .report import build_report


def _bounded_sections(case, has_reference):
    scored = case["detector"]["score"] is not None
    incompatible = any(row.get("unit_invalid") for row in case["observations"])
    follow_up = ("Check the recorded units against the instrument and request another measurement."
                 if incompatible else "Review field and instrument records and compare adjacent readings.")
    return {
        "actions": {"mode": "recommendation", "text": follow_up, "evidence_ids": []},
        "severity": {
            "mode": "statistical" if scored else "insufficient",
            "text": ("A detector result is available. Interpret it as a statistical signal."
                     if scored else "Detector score unavailable for this input."),
            "evidence_ids": [],
        },
        "regulatory": {
            "mode": "reference_only" if has_reference else "insufficient",
            "text": ("The cited comparison has a limited scope."
                     if has_reference else "No applicable reference is available for a comparison."),
            "evidence_ids": [],
        },
    }


def assess_narrative(case, raw, policy):
    facts = build_report(case)
    try:
        draft = parse(raw)
        if not isinstance(draft, dict) or set(draft) != {"relations", "sections"}:
            raise ValueError("Expected a structured narrative draft")
        draft["relations"] = {
            ref["rule_id"]: ref["relation"]
            for row in facts["observations"] for ref in row["references"]
        }
        if not isinstance(draft["sections"], dict):
            raise ValueError("Expected report sections")
        draft["sections"].update(_bounded_sections(case, bool(draft["relations"])))
        text = complete_report(canonical(draft), case)
        issues = verify(text, case, policy)
    except (ValueError, TypeError, RecursionError) as exc:
        return None, [{"code": "STRUCTURED_OUTPUT", "field": "report", "detail": str(exc)}]
    return {"text": text, "status": "NEEDS_REVIEW" if issues else "AUTO_PASSED"}, issues


def generate_local(case, policy):
    if policy["ollama_url"].rstrip("/") != "http://127.0.0.1:11434":
        raise ValueError("Use the local Ollama endpoint")
    packet = probe_one(case, policy)
    state, _ = assess_narrative(case, packet["raw"], policy)
    return build_report(case, state, policy=policy)
