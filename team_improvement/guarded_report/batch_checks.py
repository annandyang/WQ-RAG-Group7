"""Check the guarded report against its frozen input without running inference."""

from decimal import Decimal, DecimalException, localcontext

from wqverify.facts import UNIT


_REPORT_FIELDS = {"case_id", "station_id", "timestamp", "output_status", "review_required",
                  "detector", "observations", "sections"}
_OBSERVATION_FIELDS = {"parameter", "value", "unit", "z", "unit_status", "reference_status",
                       "references"}
_DETECTOR_FIELDS = ("score", "threshold", "severity")
_RULE_FIELDS = ("rule_id", "source_id", "chunk_id", "unit", "lower", "upper",
                "lower_closed", "upper_closed")
_SCOPE_FIELDS = ("purpose", "water_body", "jurisdiction", "valid_from", "valid_to")


def _by_key(rows, field, label, issues):
    if not isinstance(rows, list):
        issues.append(f"{label}: expected list")
        return {}
    items = {}
    for row in rows:
        key = row.get(field) if isinstance(row, dict) else None
        if not isinstance(key, str) or not key:
            issues.append(f"{label}: missing {field}")
        elif key in items:
            issues.append(f"{label}: duplicate {field} {key}")
        else:
            items[key] = row
    return items


def _same_value(actual, expected):
    if type(expected) in (int, float):
        return type(actual) in (int, float) and actual == expected
    return type(actual) is type(expected) and actual == expected


def _interval_side(observation, rule):
    dimension, observation_factor = UNIT[observation["unit"]]
    reference_dimension, reference_factor = UNIT[rule["unit"]]
    if dimension != reference_dimension:
        raise ValueError("incompatible reference dimension")

    # Compare values in the canonical unit rather than reusing the report's
    # rational conversion of the observation into the reference unit.
    with localcontext() as context:
        context.prec = 80
        value = Decimal(str(observation["value"])) * Decimal(str(observation_factor))
        if not value.is_finite():
            raise ValueError("non-finite observation")
        scale = Decimal(str(reference_factor))
        for bound, side in (("lower", "below"), ("upper", "above")):
            if rule[bound] is None:
                continue
            end = Decimal(str(rule[bound])) * scale
            if not end.is_finite():
                raise ValueError("non-finite reference bound")
            comparison = value.compare(end)
            outside = comparison < 0 if bound == "lower" else comparison > 0
            if outside or (comparison == 0 and not rule[f"{bound}_closed"]):
                return side
    return "within"


def _audit_sections(report, evidence, issues):
    status = report.get("output_status")
    sections = report.get("sections")
    if status == "FACTS_ONLY":
        if report.get("review_required") is not True:
            issues.append("review_required: blocked report must require review")
        if "sections" not in report or sections is not None:
            issues.append("sections: blocked report must have null narrative")
        return
    if status != "MODEL_AUTO_PASSED":
        issues.append("output_status: unknown report status")
        return
    if report.get("review_required") is not False:
        issues.append("review_required: accepted report must not be blocked")
    if not isinstance(sections, dict) or not sections:
        issues.append("sections: accepted report has no narrative")
        return
    for name, section in sorted(sections.items()):
        citations = section.get("citations") if isinstance(section, dict) else None
        if not isinstance(citations, list):
            issues.append(f"sections.{name}: malformed citations")
            continue
        for pair in citations:
            if (not isinstance(pair, list) or len(pair) != 2
                    or not all(isinstance(value, str) for value in pair)
                    or tuple(pair) not in evidence):
                issues.append(f"sections.{name}: citation not present in frozen evidence")


def _audit_observation(raw, row, rules, issues):
    parameter = raw["parameter"]
    if set(row) != _OBSERVATION_FIELDS:
        issues.append(f"{parameter}: unexpected observation fields")
    for field in ("value", "unit", "z"):
        if field not in row or not _same_value(row[field], raw[field]):
            issues.append(f"{parameter}.{field}: changed from frozen observation")
    incompatible = raw.get("unit_invalid", False)
    expected_unit_status = "incompatible" if incompatible else "ok"
    if row.get("unit_status") != expected_unit_status:
        issues.append(f"{parameter}.unit_status: inconsistent with input")
    expected = {} if incompatible else {r["rule_id"]: r for r in rules}
    status = ("INCOMPATIBLE_UNIT" if incompatible else
              "SCOPED_REFERENCE" if expected else "NO_APPLICABLE_REFERENCE")
    if row.get("reference_status") != status:
        issues.append(f"{parameter}.reference_status: expected {status}")
    references = _by_key(row.get("references"), "rule_id", f"{parameter}.references", issues)
    if references.keys() != expected.keys():
        issues.append(f"{parameter}.references: changed applicable rule set")
    for rule_id, rule in sorted(expected.items()):
        if rule_id not in references:
            continue
        reference = references[rule_id]
        label = f"{parameter}.references.{rule_id}"
        if set(reference) != set(_RULE_FIELDS) | {"relation", "scope"}:
            issues.append(f"{label}: unexpected reference fields")
        for field in _RULE_FIELDS:
            if field not in reference or not _same_value(reference[field], rule[field]):
                issues.append(f"{label}.{field}: changed frozen reference")
        if reference.get("scope") != {key: rule[key] for key in _SCOPE_FIELDS}:
            issues.append(f"{label}.scope: changed frozen reference scope")
        try:
            expected_side = _interval_side(raw, rule)
        except (KeyError, DecimalException, ValueError):
            issues.append(f"{label}: reference interval cannot be compared")
        else:
            if reference.get("relation") != expected_side:
                issues.append(f"{label}.relation: expected {expected_side}")


def audit_report(case, report) -> list[str]:
    """Return deterministic field issues for one real or controlled case and report."""
    if not isinstance(report, dict):
        return ["report: expected object"]
    issues = []
    if case.get("kind") not in {"real", "controlled"}:
        return ["case.kind: expected real or controlled"]
    if set(report) != _REPORT_FIELDS:
        issues.append("report: unexpected top-level fields")
    for field in ("case_id", "station_id", "timestamp"):
        if report.get(field) != case[field]:
            issues.append(f"{field}: changed frozen case identity")
    detector = report.get("detector")
    if not isinstance(detector, dict) or set(detector) != set(_DETECTOR_FIELDS):
        issues.append("detector: unexpected detector fields")
    if isinstance(detector, dict):
        for field in _DETECTOR_FIELDS:
            if field not in detector or not _same_value(detector[field], case["detector"][field]):
                issues.append(f"detector.{field}: changed frozen detector value")
            elif case["kind"] == "controlled" and detector[field] is not None:
                issues.append(f"detector.{field}: controlled report must preserve unavailability")

    evidence = {(item["source_id"], item["chunk_id"]): item for item in case["evidence"]}
    _audit_sections(report, evidence, issues)
    raw = _by_key(case["observations"], "parameter", "case.observations", issues)
    actual = _by_key(report.get("observations"), "parameter", "observations", issues)
    if len(raw) != 5 or actual.keys() != raw.keys():
        issues.append("observations: changed frozen parameter set")
    rules_by_parameter = {parameter: [] for parameter in raw}
    date = case["timestamp"][:10]
    for rule_id, rule in sorted(_by_key(case["rules"], "rule_id", "case.rules", issues).items()):
        if rule["applicability"] != "confirmed":
            continue
        label = f"case.rules.{rule_id}"
        source = evidence.get((rule["source_id"], rule["chunk_id"]))
        if not source or not rule["exact_quote"] or rule["exact_quote"] not in source["text"]:
            issues.append(f"{label}: reference anchor not present in frozen evidence")
        parameter = rule["parameter"]
        if (parameter not in rules_by_parameter or case["station_id"] not in rule["stations"]
                or not rule["valid_from"] <= date <= rule["valid_to"]):
            issues.append(f"{label}: reference outside frozen station, parameter or date scope")
            continue
        rules_by_parameter[parameter].append(rule)
    for parameter in sorted(actual.keys() & raw.keys()):
        _audit_observation(raw[parameter], actual[parameter], rules_by_parameter[parameter], issues)
    return issues
