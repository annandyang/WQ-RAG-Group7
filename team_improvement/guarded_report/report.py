"""Render determinate measurements and scope, with an optional checked explanation."""

from fractions import Fraction

from wqverify.facts import UNIT, applicable, compare_interval, validate_case
from wqverify.verifier import parse, verify

_SCOPE_FIELDS = ("purpose", "water_body", "jurisdiction", "valid_from", "valid_to")
_BOUND_FIELDS = ("lower", "upper")
_RULE_FIELDS = ("rule_id", "source_id", "chunk_id", "unit", "lower", "upper",
                "lower_closed", "upper_closed")
_DETECTOR_FIELDS = ("score", "threshold", "severity")


def _reference_result(row, rule):
    # Preserve supplied decimal precision at open and closed interval boundaries.
    source_factor = Fraction(str(UNIT[row["unit"]][1]))
    reference_factor = Fraction(str(UNIT[rule["unit"]][1]))
    value = Fraction(str(row["value"])) * source_factor / reference_factor
    interval = dict(rule)
    for bound in _BOUND_FIELDS:
        if rule[bound] is not None:
            interval[bound] = Fraction(str(rule[bound]))
    return {
        **{key: rule[key] for key in _RULE_FIELDS},
        "relation": compare_interval(value, interval),
        "scope": {key: rule[key] for key in _SCOPE_FIELDS},
    }


def _observation(row, case):
    incompatible = row.get("unit_invalid", False)
    rules = [] if incompatible else applicable(case, row["parameter"])
    references = [_reference_result(row, rule) for rule in rules]
    if incompatible:
        reference_status = "INCOMPATIBLE_UNIT"
    elif references:
        reference_status = "SCOPED_REFERENCE"
    else:
        reference_status = "NO_APPLICABLE_REFERENCE"
    return {
        "parameter": row["parameter"],
        "value": row["value"],
        "unit": row["unit"],
        "z": row["z"],
        "unit_status": "incompatible" if incompatible else "ok",
        "reference_status": reference_status,
        "references": references,
    }


def build_report(case, state=None, *, policy=None):
    """Return checked input facts even when a full explanation is unavailable."""
    validate_case(case)
    model_sections = None
    observations = [_observation(row, case) for row in case["observations"]]
    if state and state.get("status") == "AUTO_PASSED" and policy is not None:
        text = state.get("text")
        if not verify(text, case, policy):
            previous = parse(text)
            expected = {
                ref["rule_id"]: ref["relation"]
                for row in observations for ref in row["references"]
            }
            actual = {
                ref["id"]: ref["relation"]
                for row in previous["obs"] for ref in row["refs"] if ref["id"] is not None
            }
            if expected == actual:
                model_sections = previous["sections"]
    status = "FACTS_ONLY" if model_sections is None else "MODEL_AUTO_PASSED"
    return {
        "case_id": case["case_id"],
        "station_id": case["station_id"],
        "timestamp": case["timestamp"],
        "output_status": status,
        "review_required": model_sections is None,
        "detector": {key: case["detector"][key] for key in _DETECTOR_FIELDS},
        "observations": observations,
        "sections": model_sections,
    }


def render_text(report):
    """Format a CLI report without turning a reference comparison into a safety verdict."""
    lines = [
        f'{report["station_id"]} | {report["timestamp"]} | {report["output_status"]}',
    ]
    for key, value in report["detector"].items():
        display = "unavailable" if value is None else str(value)
        lines.append(f"{key}: {display}")
    for row in report["observations"]:
        z = "unavailable" if row["z"] is None else f'{row["z"]:.4g}'
        lines.append(f'{row["parameter"]}: {row["value"]} {row["unit"]} (z: {z})'
                     f' | {row["reference_status"]}')
        for ref in row["references"]:
            left = "[" if ref["lower_closed"] else "("
            right = "]" if ref["upper_closed"] else ")"
            lower = "-inf" if ref["lower"] is None else str(ref["lower"])
            upper = "inf" if ref["upper"] is None else str(ref["upper"])
            scope = ref["scope"]
            lines.append(
                f'  {ref["relation"]} {left}{lower}, {upper}{right} {ref["unit"]} '
                f'| {ref["source_id"]}/{ref["chunk_id"]}'
            )
            lines.append(
                f'  Reference scope: {scope["purpose"]}; {scope["water_body"]}; '
                f'{scope["jurisdiction"]}; {scope["valid_from"]} to {scope["valid_to"]}'
            )
    if report["review_required"]:
        lines.append("A full explanation still requires review. The event cause is unconfirmed.")
    else:
        lines.append("Following explanation passed the automatic rules. Evidence support remains subject to human evaluation.")
        for name, section in report["sections"].items():
            citations = ", ".join("/".join(pair) for pair in section["citations"])
            location = f" [{citations}]" if citations else ""
            lines.append(f'{name} ({section["mode"]}): {section["text"]}{location}')
    return "\n".join(lines)
