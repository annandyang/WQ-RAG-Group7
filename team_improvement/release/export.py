import argparse
import hashlib
from pathlib import Path

from wqverify.protocol import check_lock
from wqverify.grounded import draft_prompt
from wqverify.verifier import parse

from .policy import assess, evaluate_v22
from .evaluate import compare, controlled, decision, lines, read, save, summarize


def export(seal, archive, drafts, out):
    lock = check_lock(seal)
    policy = read(seal / "policy.json")
    real = read(seal / "real.json")
    legacy = {r["case_id"]: r for r in lines(seal.parent / "test_controlled_v1/outputs.jsonl")}
    observed = read(archive / "other_windows_frozen/cases.json")
    cases = {c["case_id"]: c for c in real + observed}
    logs = [r for name in ("real_pilot", "real_remaining", "other_windows_run")
            for r in lines(archive / name / "local_outputs.jsonl")]
    stored = [r.get("local_model") or r["model_result"] for r in logs]
    if len(cases) != 144 or len(logs) != 144 or set(cases) != {x["case_id"] for x in stored}:
        raise ValueError("Unexpected real sample")
    out.mkdir(exist_ok=True)
    availability = []
    windows = []
    name = "llama3"
    path = drafts / "llama3_controlled.jsonl"
    packets = lines(path)
    digest = lock["model"]["digest"]
    if policy["model"] != "llama3:8b" or any(
        p["model"] != policy["model"] or p["digest"] != digest or p["done_reason"] != "stop"
        for p in packets
    ):
        raise ValueError("Unexpected local generation")
    inputs = read(seal / "controlled.json")
    pairs, checks = controlled(inputs, read(seal / "controlled_spec.json"), packets, name, policy, legacy)
    manifest = [dict(run=path.stem, model_digest=digest, calls=len(packets),
                     seconds=round(sum(x["seconds"] for x in packets), 2),
                     log_sha256=hashlib.sha256(path.read_bytes()).hexdigest())]
    contexts, changes = [], []
    for case, event in list(zip(inputs, packets)) + [(cases[r["case_id"]], r) for r in stored]:
        report, _, pointers = assess(case, event["raw"], policy)
        old, _ = evaluate_v22(case, event["raw"], policy)
        if old["review_required"] != report["review_required"]:
            confidence = parse(event["raw"])["sections"]["confidence"]
            changes.append(dict(case=case["case_id"], kind=case["kind"],
                                before=old["output_status"], after=report["output_status"],
                                confidence=confidence["text"], references=len(pointers),
                                handling="context_only" if pointers else "wording"))
        if not pointers:
            continue
        if report["review_required"] or report["sections"]["confidence"]["citations"]:
            raise ValueError("Check disposition of review context")
        for source, chunk in pointers:
            contexts.append(dict(case=case["case_id"], source=source, chunk=chunk,
                                 use="context_only", support="not_assessed"))
    save(out / "context.csv", contexts)
    save(out / "changes.csv", changes)
    for i, event in enumerate(stored):
        case = cases[event["case_id"]]
        score = case["detector"]["score"]
        if score is None or str(score) not in draft_prompt(case):
            raise ValueError("Missing detector score in real prompt")
        sentence = parse(event["raw"])["sections"]["confidence"]["text"]
        audit = dict(model=name, case=case["case_id"], score=score,
                     draft_denies_score=int("detector score unavailable." in sentence.lower()))
        for ver, rep, issues in compare(case, event["raw"], policy):
            text = (rep["sections"] or {}).get("confidence", {}).get("text", "")
            audit[ver + "_denial_released"] = int("detector score unavailable." in text.lower())
            if ver == "V2" and rep != logs[i]["report"]:
                raise ValueError(f"Replay differs for {case['case_id']}")
            row = decision(name, case, ver, rep, issues)
            row["group"] = case["case_id"].split("-W")[0]
            row["representative"] = int(case in real)
            windows.append(row)
        availability.append(audit)

    dev = seal.parent / "dev_seal_v4"
    for n in (1, 2):
        packet = lines(seal.parent / f"guarded_prompt_controlled_v{n}/responses.jsonl")
        data, _ = controlled(read(dev / "controlled.json"), read(dev / "controlled_spec.json"),
                             packet, f"dev{n}", read(dev / "policy.json"))
        pairs.extend(data)
    for file, rows in (("windows", windows), ("pairs", pairs), ("controlled", checks), ("runs", manifest)):
        save(out / f"{file}.csv", rows)
    save(out / "availability.csv", availability)
    summarize(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("seal", "archive", "drafts", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    export(args.seal, args.archive, args.drafts, args.output)
