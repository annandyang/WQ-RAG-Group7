"""Evaluate the optional confidence clarification on intact archived reports."""

import argparse
from collections import Counter
import json
from pathlib import Path

from wqverify.common import file_sha, index_cases, load
from wqverify.protocol import check_lock
from wqverify.verifier import parse

from .audit_batch import audit
from .batch_checks import audit_report
from .confidence_clarification import assess_with_clarification
from .local_explainer import assess_narrative
from .report import build_report


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def read_run(folder, model_key):
    recorded = load(folder / "summary.json")
    file = folder / "local_outputs.jsonl"
    digest = file_sha(file)
    if digest != recorded.get("private_outputs_sha", recorded.get("private_output_sha256")):
        raise ValueError("Saved outputs changed")
    rows = read_jsonl(file)
    return index_cases({
        "case_id": row["metrics"]["case_id"],
        "raw": row[model_key]["raw"] if row[model_key] else None,
        "saved_report": row["report"],
    } for row in rows), digest


def replay(cases, rows, policy):
    by_case = index_cases(cases)
    if rows.keys() != by_case.keys():
        raise ValueError("Expected every archived case exactly once")
    counts, clarified_cases = Counter(), []
    for case_id, row in rows.items():
        case, raw = by_case[case_id], row["raw"]
        original, _ = assess_narrative(case, raw, policy)
        before = build_report(case, original, policy=policy)
        if row.get("saved_report", before) != before:
            raise ValueError("Could not reproduce the archived V2 report")
        state, _, clarified = assess_with_clarification(case, raw, policy)
        after = build_report(case, state, policy=policy)
        counts["v2_auto_passed"] += before["output_status"] == "MODEL_AUTO_PASSED"
        counts["clarified_auto_passed"] += after["output_status"] == "MODEL_AUTO_PASSED"
        counts["facts_audit_passed"] += not audit_report(case, after)
        if clarified:
            original_text, final_text = parse(original["text"]), parse(state["text"])
            confidence = final_text["sections"]["confidence"]
            previous = original_text["sections"]["confidence"]
            clarified_cases.append({"case_id": case_id, "before": previous["text"],
                                    "after": confidence["text"]})
            previous["text"] = confidence["text"]
            if (original_text != final_text or before["observations"] != after["observations"]
                    or before["detector"] != after["detector"]):
                raise ValueError("Clarification changed more than the confidence wording")
        elif original != state:
            raise ValueError("An untargeted report changed")
    return {"n": len(rows), **counts, "clarified_cases": clarified_cases}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for flag in ("historical-root", "reference-seal", "dev-root", "out"):
        cli.add_argument("--" + flag, type=Path, required=True)
    args = cli.parse_args()
    root, seal, dev = args.historical_root, args.reference_seal, args.dev_root
    audit(seal, root / "real_pilot", root / "real_remaining")
    policy = load(seal / "policy.json")
    first, first_sha = read_run(root / "real_pilot", "model_result")
    last, last_sha = read_run(root / "real_remaining", "model_result")
    others, others_sha = read_run(root / "other_windows_run", "local_model")
    packet = root / "other_windows_frozen"
    record = load(packet / "freeze.json")
    if record["cases_sha"] != file_sha(packet / "cases.json") or load(packet / "policy.json") != policy:
        raise ValueError("Frozen expansion inputs changed")
    if first.keys() & last.keys():
        raise ValueError("Representative archives overlap")
    result = {
        "scope": "POST_HOC_OFFLINE_REPLAY_OF_EXISTING_DRAFTS",
        "new_model_calls": 0,
        "representatives": replay(load(seal / "real.json"), first | last, policy),
        "other_windows": replay(load(packet / "cases.json"), others, policy),
        "source_outputs": {"representative_pilot": first_sha, "representative_remaining": last_sha,
                           "nonrepresentatives": others_sha},
        "clarifier_sha": file_sha(Path(__file__).with_name("confidence_clarification.py")),
    }
    dev_seal = dev / "dev_seal_v4"
    check_lock(dev_seal)
    dev_policy = load(dev_seal / "policy.json")
    for kind in ("real", "controlled"):
        dev_cases = load(dev_seal / f"{kind}.json")
        for iteration in (1, 2):
            generated = dev / f"guarded_prompt_{kind}_v{iteration}" / "responses.jsonl"
            rows = index_cases(read_jsonl(generated))
            result[f"dev_{kind}_{iteration}"] = replay(dev_cases, rows, dev_policy)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2) + "\n")
    print(result["representatives"])
    print(result["other_windows"])


if __name__ == "__main__":
    main()
