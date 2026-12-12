"""Reapply program-owned facts to the local Dev prompt trial without calling the model."""

import argparse
from collections import Counter
import json
from pathlib import Path

from wqverify.common import file_sha, index_cases, load
from wqverify.evaluation import results
from wqverify.protocol import check_lock

from .local_explainer import assess_narrative
from .report import build_report


def summarize(seal, baseline_dir, trial_dir, kind):
    cases, baseline = results(seal, kind, baseline_dir)
    old = index_cases(baseline)
    recorded = load(trial_dir / "summary.json")
    trial = trial_dir / "responses.jsonl"
    generated = index_cases(json.loads(line) for line in trial.read_text(encoding="utf-8").splitlines())
    if (set(generated) != set(old) or recorded["kind"] != kind or recorded["n"] != len(cases)
            or recorded["seal_sha"] != file_sha(seal / "LOCK.json")
            or recorded["baseline_output_sha"] != file_sha(baseline_dir / "outputs.jsonl")):
        raise ValueError("Prompt trial and original Dev run must refer to the same cases")
    policy = load(seal / "policy.json")
    outcomes = Counter()
    issues_before, issues_after = Counter(), Counter()
    for case in cases:
        row = generated[case["case_id"]]
        state, issues = assess_narrative(case, row["raw"], policy)
        result = build_report(case, state, policy=policy)
        outcomes[result["output_status"]] += 1
        issues_before.update({issue["code"] for issue in row["issues"]})
        issues_after.update({issue["code"] for issue in issues})
    return {
        **recorded,
        "observations_available": sum(outcomes.values()),
        "combined_auto_passed": outcomes["MODEL_AUTO_PASSED"],
        "combined_facts_only": outcomes["FACTS_ONLY"],
        "issue_counts_before_program_owned_fields": dict(issues_before),
        "issue_counts_after_program_owned_fields": dict(issues_after),
        "trial_responses_sha": file_sha(trial),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("seal", "baseline-real", "baseline-controlled", "trial-real", "trial-controlled", "out"):
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args()
    if check_lock(args.seal)["split"] != "dev":
        parser.error("use frozen Dev cases only")
    summary = {
        "scope": "Dev only. Local prompt calls followed by deterministic replay. Independent quality ratings pending.",
        "real": summarize(args.seal, args.baseline_real, args.trial_real, "real"),
        "controlled": summarize(args.seal, args.baseline_controlled, args.trial_controlled, "controlled"),
    }
    text = json.dumps(summary, indent=2) + "\n"
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
