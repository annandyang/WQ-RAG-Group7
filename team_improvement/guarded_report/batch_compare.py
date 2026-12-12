"""Recheck the archived 21 real windows with one new local call per case."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from time import perf_counter
from urllib.error import URLError

from wqverify.common import canonical, dump, file_sha, index_cases, load, new_dir
from wqverify.evaluation import results
from wqverify.protocol import check_lock, local_tags

from .local_explainer import assess_narrative
from .prompt_probe import probe_one
from .report import build_report


_SCOPE = "POST_HOC_RECHECK_OF_EXISTING_21_REAL_WINDOWS"
_LOCAL_URL = "http://127.0.0.1:11434"
_PILOT_MIN_AUTO_PASS = 6


def select_pilot(cases):
    """Select the first two chronologically from each reporting station."""
    stations = defaultdict(list)
    for case in cases:
        stations[case["station_id"]].append(case)
    if len(stations) != 4 or any(len(group) < 2 for group in stations.values()):
        raise ValueError("Expected 4 stations with at least 2 real windows each")
    return [case for station in sorted(stations)
            for case in sorted(stations[station], key=lambda row: (row["timestamp"], row["case_id"]))[:2]]


def summarize(rows):
    old_check = Counter(row["old_check_status"] for row in rows)
    old_repair = Counter(row["old_repair_status"] for row in rows)
    new_status = Counter(row["output_status"] for row in rows)
    cause_status = Counter(row["cause_mode"] for row in rows)
    issues = Counter(issue for row in rows for issue in set(row["issue_codes"]))
    return {
        "n": len(rows),
        "old_check_auto_passed": old_check["AUTO_PASSED"],
        "old_repair_auto_passed": old_repair["AUTO_PASSED"],
        "new_auto_passed": new_status["MODEL_AUTO_PASSED"],
        "new_facts_only": new_status["FACTS_ONLY"],
        "new_facts_reports": sum(row["facts_report_available"] for row in rows),
        "transport_errors": sum(row["call_failed"] for row in rows),
        "stop_responses": sum(row["done_reason"] == "stop" for row in rows),
        "cause_mode_of_released_explanations": {
            key: count for key, count in cause_status.items() if key != "no_released_explanation"
        },
        "new_issue_counts": dict(issues),
        "human_quality": "NOT_EVALUATED",
        "seconds_total_model_requests": round(sum(row["request_seconds"] for row in rows), 2),
    }


def evaluate_case(case, old, policy):
    started = perf_counter()
    packet, failure = None, None
    try:
        packet = probe_one(case, policy)
    except (URLError, TimeoutError, json.JSONDecodeError, KeyError, TypeError) as error:
        # No unrecorded second call. The facts report remains available.
        failure = type(error).__name__
    elapsed = perf_counter() - started
    state, issues = assess_narrative(case, packet["raw"], policy) if packet else (None, [])
    report = build_report(case, state, policy=policy)
    metrics = {
        "case_id": case["case_id"],
        "station_id": case["station_id"],
        "old_check_status": old["versions"]["check"]["status"],
        "old_repair_status": old["versions"]["repair"]["status"],
        "output_status": report["output_status"],
        "facts_report_available": bool(report["observations"]),
        "call_failed": failure is not None,
        "done_reason": packet["done_reason"] if packet else None,
        "cause_mode": report["sections"]["cause"]["mode"] if report["sections"] else "no_released_explanation",
        "issue_codes": [issue["code"] for issue in issues],
        "request_seconds": round(elapsed, 3),
    }
    return {"metrics": metrics, "report": report, "model_result": packet, "transport_error": failure}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", type=Path, required=True)
    parser.add_argument("--old-run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--after-pilot", type=Path)
    args = parser.parse_args()
    lock = check_lock(args.seal)
    if lock["split"] != "test" or lock["real"] != 21:
        parser.error("expected the archived 21-case Test seal")
    cases, old = results(args.seal, "real", args.old_run)
    old_by_id = index_cases(old)
    pilot_cases = select_pilot(cases)
    pilot_ids = [row["case_id"] for row in pilot_cases]
    policy = load(args.seal / "policy.json")
    if policy["ollama_url"].rstrip("/") != _LOCAL_URL:
        parser.error("only the local Ollama endpoint is supported")
    model = lock["model"]["digest"]
    if local_tags(_LOCAL_URL, policy["model"])["digest"] != model:
        parser.error("local model digest differs from the archived experiment")
    meta = {
        "scope": _SCOPE,
        "seal_sha": file_sha(args.seal / "LOCK.json"),
        "old_run_sha": file_sha(args.old_run / "outputs.jsonl"),
        "model_digest": model,
        "pilot_ids": pilot_ids,
        "batch_sha": file_sha(__file__),
        "report_sha": file_sha(Path(__file__).with_name("report.py")),
        "generation_sha": file_sha(Path(__file__).with_name("local_explainer.py")),
        "prompt_sha": file_sha(Path(__file__).with_name("prompt_probe.py")),
        "pilot_min_auto_pass": _PILOT_MIN_AUTO_PASS,
    }
    previous = []
    if args.after_pilot:
        receipt = load(args.after_pilot / "summary.json")
        if receipt["run"] != meta or receipt["stage"] != "pilot":
            parser.error("the pilot receipt differs from this batch definition")
        previous = receipt["cases"]
        if [row["case_id"] for row in previous] != pilot_ids:
            parser.error("pilot receipt case IDs differ")
        outcome = summarize(previous)
        if outcome["new_auto_passed"] < _PILOT_MIN_AUTO_PASS or outcome["transport_errors"]:
            parser.error("pilot gate blocked more calls")
    chosen = [case for case in cases if case["case_id"] not in pilot_ids] if previous else pilot_cases
    out = new_dir(args.out)
    dump(out / "plan.json", {"run": meta, "case_ids": [case["case_id"] for case in chosen]})
    new_rows = []
    with (out / "local_outputs.jsonl").open("w", encoding="utf-8", newline="\n") as log:
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = pool.map(lambda case: evaluate_case(case, old_by_id[case["case_id"]], policy), chosen)
            for packet in pending:
                log.write(canonical(packet) + "\n")
                log.flush()
                row = packet["metrics"]
                new_rows.append(row)
                print(row["station_id"], row["output_status"], row["cause_mode"], flush=True)
    if local_tags(_LOCAL_URL, policy["model"])["digest"] != model:
        raise ValueError("local model changed while evaluating the batch")
    rows = previous + new_rows
    summary = {"run": meta, "stage": "all" if previous else "pilot",
               "counts": summarize(rows), "cases": rows,
               "private_outputs_sha": file_sha(out / "local_outputs.jsonl")}
    dump(out / "summary.json", summary)
    print(json.dumps(summary["counts"], ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
