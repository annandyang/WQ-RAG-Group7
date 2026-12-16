import argparse
import hashlib
from pathlib import Path

from wqverify.protocol import check_lock
from wqverify.grounded import draft_prompt
from wqverify.verifier import parse

from .evaluate import compare, controlled, decision, lines, read, save, summarize


def export(seal, archive, drafts, out, include_mistral=True):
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
    windows, pairs, checks, manifest = [], [], [], []
    models = ["llama3", "mistral"] if include_mistral else ["llama3"]
    for name in models:
        path = drafts / f"{name}_controlled.jsonl"
        packets = lines(path)
        digest = packets[0]["digest"]
        if name == "llama3" and digest != lock["model"]["digest"]:
            raise ValueError("Llama model changed")
        if any(p["digest"] != digest for p in packets):
            raise ValueError("Model changed during generation")
        details, decisions = controlled(read(seal / "controlled.json"), read(seal / "controlled_spec.json"),
                                        packets, name, policy, legacy if name == "llama3" else None)
        pairs.extend(details)
        checks.extend(decisions)
        runs = [(path, packets)]
        if name == "llama3":
            events = stored
        else:
            path = drafts / "mistral_real.jsonl"
            events = lines(path)
            if [x["case_id"] for x in events] != [c["case_id"] for c in real]:
                raise ValueError("Mismatched representatives")
            runs.append((path, events))
        for source, batch in runs:
            if any(x["done_reason"] != "stop" or x["digest"] != digest for x in batch):
                raise ValueError("Unexpected stop or model change")
            manifest.append(dict(run=source.stem, model_digest=digest, calls=len(batch),
                                 seconds=round(sum(x["seconds"] for x in batch), 2),
                                 log_sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
        for i, event in enumerate(events):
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
                if name == "llama3" and ver == "V2" and rep != logs[i]["report"]:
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
