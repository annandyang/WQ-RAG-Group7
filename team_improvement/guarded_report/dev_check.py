"""Replay sealed Dev v4 logs against measurement and controlled-case checks."""

import argparse
from collections import Counter
import json
from math import isclose
from pathlib import Path

from wqverify.common import file_sha, index_cases, key_unique, load
from wqverify.evaluation import results
from wqverify.protocol import check_lock

from .report import build_report


_VERSIONS = ("check", "repair")
_RULE_FIELDS = ("rule_id", "source_id", "chunk_id", "unit", "lower", "upper",
                "lower_closed", "upper_closed")
_SCOPE_FIELDS = ("purpose", "water_body", "jurisdiction", "valid_from", "valid_to")
_PAIR_INPUTS = {
    "numeric": ("DEV-numeric-01", "03353200-G002", "Turbidity_FNU"),
    "boundary": ("DEV-boundary-01", "01646500-G001", "pH"),
    "unit": ("DEV-unit-01", "03353200-G001", "Conductivity_uScm"),
    "evidence": ("DEV-evidence-01", "14211010-G001", "pH"),
}


def _require(condition, description):
    if not condition:
        raise ValueError(description)


def _validate_report(case, state, report):
    label = case["case_id"]
    for field in ("case_id", "station_id", "timestamp", "detector"):
        _require(report[field] == case[field], f"{label}: changed {field}")
    if case["kind"] == "controlled":
        _require(all(value is None for value in report["detector"].values()),
                 f"{label}: introduced unavailable detector values")
    emitted = report["output_status"]
    _require(emitted in {"FACTS_ONLY", "MODEL_AUTO_PASSED"},
             f"{label}: invalid report status")
    _require(report["review_required"] == (emitted == "FACTS_ONLY"),
             f"{label}: incorrect review disposition")
    if state["status"] != "AUTO_PASSED" or emitted == "FACTS_ONLY":
        _require(emitted == "FACTS_ONLY" and report["sections"] is None,
                 f"{label}: unapproved narrative")
    else:
        _require(bool(report["sections"]), f"{label}: empty approved narrative")

    actual = key_unique(report["observations"], lambda row: row["parameter"])
    expected = key_unique(case["observations"], lambda row: row["parameter"])
    _require(len(expected) == 5 and actual.keys() == expected.keys(),
             f"{label}: observations not preserved")
    evidence = {(item["source_id"], item["chunk_id"]): item for item in case["evidence"]}
    for parameter, raw in expected.items():
        row = actual[parameter]
        _require(all(row[field] == raw[field] for field in ("value", "unit", "z")),
                 f"{label}: changed observation {parameter}")
        invalid = raw.get("unit_invalid", False)
        _require(row["unit_status"] == ("incompatible" if invalid else "ok"),
                 f"{label}: wrong unit status for {parameter}")
        rules = {rule["rule_id"]: rule for rule in case["rules"]
                 if rule["parameter"] == parameter and rule["applicability"] == "confirmed"
                 and not invalid}
        refs = key_unique(row["references"], lambda ref: ref["rule_id"])
        _require(refs.keys() == rules.keys(), f"{label}: changed reference set for {parameter}")
        expected_status = ("INCOMPATIBLE_UNIT" if invalid else
                           "SCOPED_REFERENCE" if rules else "NO_APPLICABLE_REFERENCE")
        _require(row["reference_status"] == expected_status,
                 f"{label}: reference status mismatch for {parameter}")
        for rid, ref in refs.items():
            rule = rules[rid]
            source = (ref["source_id"], ref["chunk_id"])
            _require(source in evidence and rule["exact_quote"] in evidence[source]["text"],
                     f"{label}: untraceable reference {rid}")
            _require(all(ref[field] == rule[field] for field in _RULE_FIELDS)
                     and ref["scope"] == {key: rule[key] for key in _SCOPE_FIELDS},
                     f"{label}: changed reference bounds or scope for {rid}")


def _check_pair(pair_type, a, b):
    """Independent expectations transcribed from the sealed Dev specification/oracle."""
    if pair_type == "numeric":
        passed = (
            a["unit"] == b["unit"] == "FNU"
            and isclose(a["value"], 267, abs_tol=1e-4)
            and b["value"] == 240.0
            and isclose(a["z"], 5.254, abs_tol=0.0005)
            and isclose(b["z"], 4.681, abs_tol=0.0005)
            and a["value"] > b["value"]
            and a["z"] > b["z"] > 0
            and a["reference_status"] == b["reference_status"] == "NO_APPLICABLE_REFERENCE"
        )
    elif pair_type == "boundary":
        x, y = (row["references"][0] for row in (a, b))
        passed = (
            a["unit"] == b["unit"] == "pH"
            and isclose(a["value"], 9.3, abs_tol=1e-6)
            and b["value"] == 8.5
            and x["relation"] == "above" and y["relation"] == "within"
            and all(ref["rule_id"] == "DEV-REF-POTOMAC-PH"
                    and ref["source_id"] == "station_01646500_potomac.txt"
                    and ref["chunk_id"] == "b4c9f48a8a037b24241edc92"
                    and ref["lower"] == 7.5 and ref["upper"] == 8.5
                    and ref["lower_closed"] and ref["upper_closed"] for ref in (x, y))
            and x["scope"] == y["scope"]
        )
    elif pair_type == "unit":
        passed = (
            a["unit"] == "\N{MICRO SIGN}S/cm" and b["unit"] == "mS/cm"
            and isclose(a["value"], 262, abs_tol=1e-4)
            and isclose(b["value"], 0.262, abs_tol=1e-7)
            and isclose(a["value"], b["value"] * 1000, rel_tol=1e-12)
            and a["z"] == b["z"] and isclose(a["z"], -2.242, abs_tol=0.0005)
            and a["unit_status"] == b["unit_status"] == "ok"
            and a["reference_status"] == b["reference_status"] == "NO_APPLICABLE_REFERENCE"
        )
    else:
        x, = a["references"]
        passed = (
            a["unit"] == b["unit"] == "pH"
            and a["value"] == b["value"] and isclose(a["value"], 7.5, abs_tol=1e-6)
            and a["z"] == b["z"]
            and x["rule_id"] == "DEV-REF-CLACKAMAS-PH"
            and (x["source_id"], x["chunk_id"]) ==
                ("station_14211010_clackamas.txt", "ceb96a1d93e921875c44d254")
            and x["lower"] == 7.0 and x["upper"] == 8.2
            and x["relation"] == "within"
            and b["reference_status"] == "NO_APPLICABLE_REFERENCE"
            and not b["references"]
        )
    _require(passed, f"{pair_type}: guarded structured result differs from the Dev oracle")


def validate_dev(seal, real_run, controlled_run):
    seal, real_run, controlled_run = map(Path, (seal, real_run, controlled_run))
    lock = check_lock(seal)
    _require(lock["split"] == "dev", "This validation accepts the sealed Dev protocol only")
    policy = load(seal / "policy.json")
    case_counts = {}
    status_counts = {}
    reports = {version: {} for version in _VERSIONS}
    for kind, run_dir, expected in (("real", real_run, 6), ("controlled", controlled_run, 8)):
        cases, records = results(seal, kind, run_dir)
        _require(len(cases) == expected and all(case["split"] == "dev" for case in cases),
                 f"Unexpected Dev {kind} dataset")
        by_case = index_cases(records)
        case_counts[kind] = len(cases)
        status_counts[kind] = {}
        for version in _VERSIONS:
            statuses = Counter()
            for case in cases:
                state = by_case[case["case_id"]]["versions"][version]
                report = build_report(case, state, policy=policy)
                _validate_report(case, state, report)
                statuses[report["output_status"]] += 1
                if kind == "controlled":
                    reports[version][case["case_id"]] = key_unique(
                        report["observations"], lambda row: row["parameter"]
                    )
            status_counts[kind][version] = dict(statuses)

    oracle = key_unique(load(seal / "oracle.json"), lambda row: row["type"])
    spec = key_unique(load(seal / "controlled_spec.json"), lambda row: row["type"])
    _require(oracle.keys() == spec.keys() == _PAIR_INPUTS.keys(), "Unexpected Dev oracle types")
    for pair_type, (pair_id, base_id, parameter) in _PAIR_INPUTS.items():
        for record in (oracle[pair_type], spec[pair_type]):
            _require((record["pair_id"], record["base_id"], record["parameter"]) ==
                     (pair_id, base_id, parameter), f"{pair_type}: unexpected oracle mapping")
        for version in _VERSIONS:
            a, b = (reports[version][f"{pair_id}-{side}"][parameter] for side in ("A", "B"))
            _check_pair(pair_type, a, b)
    return {
        "scope": "SEALED_DEV_DETERMINISTIC_REPORT_REPLAY",
        "status": "PASS",
        "cases": case_counts,
        "output_statuses": status_counts,
        "guarded_reports_validated": len(_VERSIONS) * sum(case_counts.values()),
        "controlled_pairs_validated": len(oracle),
        "oracle_checks_by_version": dict.fromkeys(_VERSIONS, len(oracle)),
        "human_labelled_effectiveness": "NOT_EVALUATED",
        "source_sha256": {
            "seal_lock": file_sha(seal / "LOCK.json"),
            "real_outputs": file_sha(real_run / "outputs.jsonl"),
            "controlled_outputs": file_sha(controlled_run / "outputs.jsonl"),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", type=Path, required=True)
    parser.add_argument("--real-run", type=Path, required=True)
    parser.add_argument("--controlled-run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New machine summary JSON")
    args = parser.parse_args()
    try:
        summary = validate_dev(args.seal, args.real_run, args.controlled_run)
        content = json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n"
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            output.write(content)
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
