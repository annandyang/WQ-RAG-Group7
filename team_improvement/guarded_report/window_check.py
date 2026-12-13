"""Measure V2 on the previously untested windows in the existing formal groups."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import perf_counter
from urllib.error import URLError

from wqverify.common import canonical, dump, file_sha, index_cases, load
from wqverify.protocol import check_lock, local_tags

from .batch_checks import audit_report
from .local_explainer import assess_narrative
from .prompt_probe import probe_one
from .report import build_report


_SCOPE = "frozen_test_nonrepresentative_windows"
_PASS = "MODEL_AUTO_PASSED"
_LOCAL_URL = "http://127.0.0.1:11434"
_TOTAL = 123


def pilot_first(cases):
    groups = defaultdict(list)
    for case in cases:
        groups[case["station_id"]].append(case)
    if len(groups) != 4 or any(len(cases) < 2 for cases in groups.values()):
        raise ValueError("The four-station pilot requires two cases per station")
    pilot_ids = {
        c["case_id"] for site in groups
        for c in sorted(groups[site], key=lambda x: (x["timestamp"], x["case_id"]))[:2]
    }
    return [c for c in cases if c["case_id"] in pilot_ids] + [
        c for c in cases if c["case_id"] not in pilot_ids
    ]


def run_case(case, policy):
    begin = perf_counter()
    packet, error, state, issues = None, None, None, []
    try:
        packet = probe_one(case, policy)
        state, issues = assess_narrative(case, packet["raw"], policy)
    except (URLError, TimeoutError, json.JSONDecodeError, KeyError, TypeError) as exc:
        error = type(exc).__name__
    report = build_report(case, state, policy=policy)
    readback = audit_report(case, report)
    cause = report["sections"]["cause"]["mode"] if report["sections"] else None
    metrics = {
        "case_id": case["case_id"], "station_id": case["station_id"], "group_id": case["group_id"],
        "window_index": case["window_index"], "status": report["output_status"],
        "fact_audit_issues": readback, "cause_mode": cause, "request_failed": error,
        "done_reason": packet["done_reason"] if packet else None,
        "generation_seconds": round(perf_counter() - begin, 3),
        "issues": [issue["code"] + "/" + issue["field"] for issue in issues],
    }
    return {"metrics": metrics, "report": report, "local_model": packet, "issues": issues}


def counts(rows):
    return {
        "attempted": len(rows),
        "auto_passed": sum(row["status"] == _PASS for row in rows),
        "facts_only": sum(row["status"] == "FACTS_ONLY" for row in rows),
        "independent_fact_audit_passed": sum(not row["fact_audit_issues"] for row in rows),
        "model_returned_normally": sum(row["done_reason"] == "stop" for row in rows),
        "request_failures": sum(row["request_failed"] is not None for row in rows),
        "cause_modes_among_passes": dict(Counter(row["cause_mode"] for row in rows
                                                if row["status"] == _PASS)),
        "issues_by_field": dict(Counter(issue for row in rows for issue in set(row["issues"]))),
    }


def summarize(records, cases, locked, representatives, plan, raw_path):
    rows = [item["metrics"] for item in records]
    by_case = index_cases(rows)
    stations = sorted({c["station_id"] for c in cases})
    collected = defaultdict(list)
    for case in cases:
        collected[case["group_id"]].append(case["case_id"])
    groups = []
    for rep in representatives:
        group_id = rep["case_id"]
        ids = collected.pop(group_id, [])
        observed = [by_case[k] for k in ids if k in by_case]
        representative_passes = rep["output_status"] == _PASS
        status = counts(observed)
        groups.append({
            "group_id": group_id,
            "representative_previously_passed": representative_passes,
            "target_nonrepresentatives": len(ids),
            "nonrepresentatives": status,
            "all_members_passed": (
                representative_passes and status["auto_passed"] == len(ids)
                if len(observed) == len(ids) else None
            ),
        })
    if collected:
        raise ValueError("A window did not belong to an archived representative")
    combined = sum(group["representative_previously_passed"] for group in groups)
    return {
        "scope": plan["scope"],
        "quality_limit": "Auto gate and exact input fidelity only. Other windows overlap and are not new event groups.",
        "n_target_nonrepresentatives": len(cases),
        "nonrepresentatives": counts(rows),
        "pilot_first_eight": counts(rows[:8]),
        "by_station": {site: counts([r for r in rows if r["station_id"] == site]) for site in stations},
        "groups": groups,
        "groups_all_windows_passed": sum(group["all_members_passed"] is True for group in groups),
        "groups_with_some_windows_blocked": sum(group["all_members_passed"] is False for group in groups),
        "groups_still_incomplete": sum(group["all_members_passed"] is None for group in groups),
        "groups_with_nonrepresentatives_blocked": sum(group["nonrepresentatives"]["facts_only"] > 0 for group in groups),
        "combined_with_prior_21": {"attempted": len(representatives) + len(rows),
                                  "auto_passed": combined + counts(rows)["auto_passed"]},
        "human_explanation_quality": "NOT_EVALUATED",
        "provenance": plan,
        "input_model_digest": locked["model_digest"],
        "private_output_sha256": file_sha(raw_path),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("packet", "reference-seal", "representative-summary", "out"):
        cli.add_argument("--" + key, type=Path, required=True)
    cli.add_argument("--through", type=int, required=True, help="Absolute target count; an existing run resumes")
    args = cli.parse_args()
    code_root = Path(__file__).parent
    lock_path = args.packet / "freeze.json"
    locked = load(lock_path)
    cases_path, policy_path = args.packet / "cases.json", args.packet / "policy.json"
    if (locked["scope"] != _SCOPE or locked["n"] != _TOTAL
            or locked["cases_sha"] != file_sha(cases_path) or locked["policy_sha"] != file_sha(policy_path)
            or any(file_sha(code_root / name) != sha for name, sha in locked["implementation"].items())):
        raise ValueError("Frozen study input or source code differs")
    original = check_lock(args.reference_seal)
    policy = load(policy_path)
    if (original["model"]["digest"] != locked["model_digest"]
            or policy != load(args.reference_seal / "policy.json")
            or policy["ollama_url"].rstrip("/") != _LOCAL_URL):
        raise ValueError("Model and policy must match the old local study")
    cases = pilot_first(load(cases_path))
    index_cases(cases)
    if len(cases) != _TOTAL or not 1 <= args.through <= len(cases):
        cli.error("invalid absolute case count")
    old_record = load(args.representative_summary)
    representatives = old_record["cases"]
    if (old_record["stage"] != "all" or len(index_cases(representatives)) != original["real"]
            or old_record["run"]["model_digest"] != locked["model_digest"]
            or old_record["run"]["seal_sha"] != file_sha(args.reference_seal / "LOCK.json")
            or any(old_record["run"][key] != file_sha(code_root / name) for key, name in (
                ("prompt_sha", "prompt_probe.py"), ("generation_sha", "local_explainer.py"),
                ("report_sha", "report.py")))):
        raise ValueError("Archived 21-case run does not match this V2")
    plan = {
        "scope": _SCOPE,
        "freeze_sha": file_sha(lock_path),
        "archive_summary_sha": file_sha(args.representative_summary),
        "runner_sha": file_sha(__file__),
    }
    if local_tags(_LOCAL_URL, policy["model"])["digest"] != locked["model_digest"]:
        raise ValueError("Ollama model differs from the archived run")

    path = args.out / "local_outputs.jsonl"
    if args.out.exists():
        if load(args.out / "run.json") != plan:
            raise ValueError("The existing run belongs to a different input or code version")
        with path.open(encoding="utf-8") as stream:
            records = [json.loads(line) for line in stream]
        if [c["case_id"] for c in cases[:len(records)]] != [r["metrics"]["case_id"] for r in records]:
            raise ValueError("Stored results must follow the frozen run order")
    else:
        args.out.mkdir(parents=True)
        dump(args.out / "run.json", plan)
        records = []
    if args.through < len(records):
        raise ValueError("Requested total is below the existing records")
    with path.open("a", encoding="utf-8", newline="\n") as log:
        with ThreadPoolExecutor(max_workers=2) as workers:
            pending = workers.map(lambda case: run_case(case, policy), cases[len(records):args.through])
            for record in pending:
                log.write(canonical(record) + "\n")
                log.flush()
                records.append(record)
                row = record["metrics"]
                print(len(records), row["case_id"], row["status"], row["request_failed"] or "",
                      ",".join(row["issues"]), flush=True)
    if local_tags(_LOCAL_URL, policy["model"])["digest"] != locked["model_digest"]:
        raise ValueError("Model digest changed mid-run")
    for case, record in zip(cases, records):
        if audit_report(case, record["report"]) != record["metrics"]["fact_audit_issues"]:
            raise ValueError("Fact audit does not match the logged report")
    result = summarize(records, cases, locked, representatives, plan, path)
    summary = args.out / "summary.json"
    scratch = summary.with_suffix(".tmp")
    with scratch.open("x", encoding="utf-8", newline="\n") as buffer:
        buffer.write(json.dumps(result, indent=2) + "\n")
    scratch.replace(summary)
    print(json.dumps(result["nonrepresentatives"]), flush=True)


if __name__ == "__main__":
    main()
