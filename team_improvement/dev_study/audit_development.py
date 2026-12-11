"""Export lightweight development-run aggregates without evidence or responses."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from wqverify.common import dump, file_sha, load, read_csv, write_csv
from wqverify.evaluation import results
from wqverify.grouping import timestamp

RUNS = (
    ("v1", "real", "dev_seal_v1", "dev_real_v1"),
    ("v2", "real", "dev_seal_v2", "dev_real_v2"),
    ("v2", "controlled", "dev_seal_v2", "dev_controlled_v2"),
)


def collect_run(base, version, kind, seal_name, run_name):
    seal, run = base / seal_name, base / run_name
    sources, rows = results(seal, kind, run)
    lock = load(seal / "LOCK.json")
    manifest = load(run / "run_manifest.json")
    if lock["split"] != "dev" or manifest["split"] != "dev":
        raise ValueError("Only development results may be exported here")
    calls = [call for row in rows for call in row["calls"]]
    ok = [call for call in calls if not call["error"]]
    summary = {
        "iteration": version,
        "kind": kind,
        "inputs": len(sources),
        "model": lock["model"]["name"],
        "model_digest": lock["model"]["digest"],
        "policy": manifest["policy"],
        "total_calls": len(calls),
        "successful_calls": len(ok),
        "terminations": dict(Counter(call["metadata"].get("done_reason") or "unknown" for call in ok)),
        "median_call_seconds": round(median(c["seconds"] for c in calls), 3),
        "sum_call_seconds": round(sum(c["seconds"] for c in calls), 3),
        "repair_calls": sum(r["repair_attempted"] for r in rows),
        "status_counts": {
            arm: dict(Counter(row["versions"][arm]["status"] for row in rows))
            for arm in ("original", "facts", "check", "repair")
        },
        "initial_issue_cases": dict(Counter(code for row in rows for code in {i["code"] for i in row["initial_issues"]})),
        "final_issue_cases": dict(Counter(code for row in rows for code in {i["code"] for i in row["final_issues"]})),
        "seal_sha256": file_sha(seal / "LOCK.json"),
        "output_sha256": file_sha(run / "outputs.jsonl"),
    }
    details = [
        {
            "iteration": version,
            "kind": kind,
            "dev_case": row["case_id"],
            "station": row["station_id"],
            "original_status": row["versions"]["original"]["status"],
            "facts_status": row["versions"]["facts"]["status"],
            "check_status": row["versions"]["check"]["status"],
            "repair_status": row["versions"]["repair"]["status"],
            "calls": len(row["calls"]),
            "call_errors": sum(bool(c["error"]) for c in row["calls"]),
            "initial_issue_codes": "|".join(sorted({i["code"] for i in row["initial_issues"]})),
            "final_issue_codes": "|".join(sorted({i["code"] for i in row["final_issues"]})),
        }
        for row in rows
    ]
    return summary, details


def export_audit(base, out):
    exported = base / "export_draft"
    groups = load(exported / "manifest.DRAFT.json")
    windows = {(r["station_id"], str(r["window_index"])): r for r in load(exported / "all_alert_windows.json")}
    seen = []
    for row in read_csv(exported / "continuity.csv"):
        if row["previously_seen"] != "True":
            continue
        station, index = row["station_id"], int(row["window_index"])
        times = [timestamp(s) for s in windows[station, str(index)]["times"]]
        max_step = max(int((b - a).total_seconds()) for a, b in zip(times, times[1:]))
        members = [g for g in groups if g["station_id"] == station and index in g["members"]]
        if members and (len(members) != 1 or members[0]["split"] != "dev"):
            raise ValueError("Previously seen case leaked into a non-development group")
        seen.append({
            "station": station, "window": index, "max_step_seconds": max_step,
            "development_group": members[0]["group_id"] if members else None,
        })
    station_counts = read_csv(exported / "counts.csv")
    for row in station_counts:
        assignments = Counter(g["split"] for g in groups if g["station_id"] == row["station_id"])
        row["dev_count"], row["test_count"] = assignments["dev"], assignments["test"]

    audit, all_details = [], []
    for args in RUNS:
        summary, details = collect_run(base, *args)
        audit.append(summary)
        all_details.extend(details)

    out.mkdir(parents=True, exist_ok=False)
    write_csv(out / "station_counts.csv", station_counts, list(station_counts[0]))
    write_csv(out / "case_status.csv", all_details, list(all_details[0]))
    dump(out / "observations.json", {
        "scope": "development engineering validation",
        "independent_human_labels": 0,
        "formal_test_generation_calls": 0,
        "previously_seen_windows": seen,
        "group_export_sha256": file_sha(exported / "manifest.DRAFT.json"),
        "retrieval_provenance_sha256": file_sha(base / "evidence_draft/retrieval_provenance.json"),
        "runs": audit,
    })
    for name in ("station_counts.csv", "case_status.csv", "observations.json"):
        path = out / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    export_audit(args.runtime, args.out)
