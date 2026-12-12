"""Independently check the measurements in both phases of a guarded report recheck."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from wqverify.common import file_sha, index_cases, load
from wqverify.protocol import check_lock

from .batch_checks import audit_report
from .batch_compare import summarize


def _read_stage(folder):
    summary = load(folder / "summary.json")
    captured = folder / "local_outputs.jsonl"
    if summary["private_outputs_sha"] != file_sha(captured):
        raise ValueError("Private output digest changed")
    with captured.open(encoding="utf-8") as stream:
        return summary, [json.loads(line) for line in stream]


def audit(seal, pilot_dir, remaining_dir):
    lock = check_lock(seal)
    pilot, first = _read_stage(pilot_dir)
    complete, rest = _read_stage(remaining_dir)
    if (lock["split"] != "test" or pilot["run"] != complete["run"]
            or pilot["stage"] != "pilot" or complete["stage"] != "all"):
        raise ValueError("The two phases do not match")
    if complete["run"]["seal_sha"] != file_sha(seal / "LOCK.json"):
        raise ValueError("Results do not match sealed inputs")
    cases = index_cases(load(seal / "real.json"))
    rows = first + rest
    metrics = [row["metrics"] for row in rows]
    if complete["cases"] != metrics or index_cases(metrics).keys() != cases.keys():
        raise ValueError("Missing or duplicate results")
    if pilot["cases"] != [row["metrics"] for row in first]:
        raise ValueError("Pilot results do not match")
    if summarize(metrics) != complete["counts"]:
        raise ValueError("Outcome counts do not match")

    flagged = {}
    by_site = defaultdict(list)
    for row in rows:
        report = row["report"]
        case = cases[row["metrics"]["case_id"]]
        issues = audit_report(case, report)
        if issues:
            flagged[case["case_id"]] = issues
        if report["output_status"] != row["metrics"]["output_status"]:
            raise ValueError("Status differs between metrics and report")
        by_site[case["station_id"]].append(row["metrics"])

    return {
        "scope": complete["run"]["scope"],
        "quality_limit": "Recheck after the prior aggregate was known. Independent human text and cause assessment pending.",
        "pilot": summarize([row["metrics"] for row in first]),
        "all": summarize(metrics),
        "by_site": {site: summarize(group) for site, group in sorted(by_site.items())},
        "facts_matching_sealed_input": len(rows) - len(flagged),
        "fact_audit_issues": flagged,
        "human_evidence_support": "NOT_EVALUATED",
        "human_useful_coverage": "NOT_EVALUATED",
        "median_local_request_seconds": round(median(row["request_seconds"] for row in metrics), 2),
        "provenance": complete["run"],
        "private_output_digests": {
            "pilot": pilot["private_outputs_sha"],
            "remaining": complete["private_outputs_sha"],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("seal", "pilot", "remaining", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    summary = audit(args.seal, args.pilot, args.remaining)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(summary, stream, indent=2)
        stream.write("\n")
    print(summary["all"])
    print("Independent facts audit:", summary["facts_matching_sealed_input"])
    if summary["fact_audit_issues"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
