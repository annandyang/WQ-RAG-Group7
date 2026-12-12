"""Summarize checked development/test model runs without exporting raw evidence or rater files."""
import argparse
from collections import Counter
import csv
from pathlib import Path
from statistics import mean, median

from wqverify.common import VERSIONS, file_sha, load
from wqverify.evaluation import RELEASED, results

RUNS = (
    ("dev", "v3", "real", "dev_seal_v3", "dev_real_v3"),
    ("dev", "v3", "controlled", "dev_seal_v3", "dev_controlled_v3"),
    ("dev", "v4", "real", "dev_seal_v4", "dev_real_v4"),
    ("dev", "v4", "controlled", "dev_seal_v4", "dev__v4"),
    ("test", "v1", "real", "test_seal_v1", "test_real_v1"),
    ("test", "v1", "controlled", "test_seal_v1", "test_controlled_v1"),
)


def aggregate(base, run_definition):
    phase, iteration, kind, seal_dir, run_dir = run_definition
    seal, run = base / seal_dir, base / run_dir
    case_rows, checked = results(seal, kind, run)
    lock = load(seal / "LOCK.json")
    manifest = load(run / "run_manifest.json")
    if lock["split"] != phase or manifest["split"] != phase:
        raise ValueError("Unexpected split")
    calls = [c for row in checked for c in row["calls"]]
    observations = []
    for row in checked:
        versions = row["versions"]
        initial = sorted({x["code"] for x in row["initial_issues"]})
        final = sorted({x["code"] for x in row["final_issues"]})
        observations.append({
            "split": phase, "iteration": iteration, "kind": kind, "case": row["case_id"],
            "station": row["station_id"], **{arm: versions[arm]["status"] for arm in VERSIONS},
            "initial_issue_codes": "|".join(initial), "final_issue_codes": "|".join(final),
            "calls": len(row["calls"]), "transport_errors": sum(bool(c["error"]) for c in row["calls"]),
        })
    n = len(checked)
    arm_cost = {}
    for arm in VERSIONS:
        per_case = []
        for row in checked:
            arm_calls = [c for c in row["calls"] if
                         (c["kind"] == "original" if arm == "original"
                          else c["kind"] == "initial" or (arm == "repair" and c["kind"] == "repair"))]
            per_case.append(sum(c["seconds"] for c in arm_calls))
        arm_cost[arm] = round(mean(per_case), 3)
    return {
        "split": phase, "iteration": iteration, "kind": kind, "n": n,
        "calls": len(calls), "successful_calls": sum(not r["error"] for r in calls),
        "finished_by_reason": dict(sorted(Counter(str(c["metadata"].get("done_reason")) for c in calls).items())),
        "median_call_seconds": round(median(c["seconds"] for c in calls), 3),
        "seconds_per_case_mean_by_arm": arm_cost,
        "status_by_arm": {arm: dict(Counter(row["versions"][arm]["status"] for row in checked)) for arm in VERSIONS},
        "automatic_release_by_arm": {arm: sum(row["versions"][arm]["status"] in RELEASED for row in checked) for arm in VERSIONS},
        "repair_attempts": sum(row["repair_attempted"] for row in checked),
        "repair_released_after_check_blocked": sum(
            row["versions"]["check"]["status"] not in RELEASED and row["versions"]["repair"]["status"] in RELEASED
            for row in checked
        ),
        "initial_issue_cases": dict(sorted(Counter(i for o in observations for i in o["initial_issue_codes"].split("|") if i).items())),
        "final_issue_cases": dict(sorted(Counter(i for o in observations for i in o["final_issue_codes"].split("|") if i).items())),
        "case_inputs_sha256": manifest["cases_sha"], "seal_sha256": file_sha(seal / "LOCK.json"),
        "outputs_sha256": file_sha(run / "outputs.jsonl"), "model_digest": lock["model"]["digest"],
    }, observations


def main():
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dev-only", action="store_true")
    args = parser.parse_args()
    results = [aggregate(args.runtime, definition) for definition in RUNS
               if not args.dev_only or definition[0] == "dev"]
    rows = [o for _, partition in results for o in partition]
    summaries = {"scope": "Automatic release and measured call costs, not human ratings.",
                 "sealed_runs": [s for s, _ in results]}
    args.out.mkdir(parents=True, exist_ok=False)
    with (args.out/"case_status.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (args.out/"machine_results.json").write_bytes((json.dumps(summaries,indent=2,ensure_ascii=False)+"\n").encode("utf-8"))
    for summary, _ in results:
        print(summary["split"], summary["iteration"], summary["kind"], summary["n"],
              summary["successful_calls"], "/", summary["calls"], summary["automatic_release_by_arm"])


if __name__ == "__main__":
    main()
