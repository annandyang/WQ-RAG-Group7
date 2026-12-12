"""Compare a local conservative drafting prompt with the existing Dev first drafts."""

import argparse
import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from wqverify.common import canonical, dump, file_sha, load, new_dir
from wqverify.evaluation import results
from wqverify.grounded import complete_report, draft_prompt, response_schema
from wqverify.protocol import check_lock, local_tags
from wqverify.verifier import verify


_OLD_CAUSE = ("For cause, use mode hypothesis for a tentative case-specific inference, and cite an excerpt; "
              "otherwise use insufficient and say which event evidence is missing.")
_NEW_CAUSE = """For cause, prefer insufficient unless an excerpt directly links this monitoring event to a specific cause. General water quality guides and station background alone cannot establish this link. When the evidence cannot establish a case-specific cause, set mode to insufficient, set evidence_ids to [], and set text to "Insufficient event evidence to identify a cause. Look for field observations and instrument records." If an excerpt supports a hypothesis about this event, cite the supporting alias and qualify the sentence using "may". Do not copy field instructions, example placeholders, or generic literature explanations into the cause section."""


def probe_one(case, policy):
    prompt = draft_prompt(case)
    if _OLD_CAUSE not in prompt:
        raise ValueError("The reference prompt changed")
    prompt = prompt.replace(_OLD_CAUSE, _NEW_CAUSE, 1)
    request = Request(
        policy["ollama_url"].rstrip("/") + "/api/chat",
        data=canonical({
            "model": policy["model"],
            "messages": [{"role": "user", "content": prompt}],
            "format": response_schema(case),
            "stream": False,
            "options": {"temperature": policy["temperature"], "num_predict": policy["max_tokens"],
                        "seed": policy["seed"], "num_ctx": policy["num_ctx"]},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(request, timeout=policy["timeout_seconds"]) as response:
        data = json.load(response)
    raw = data["message"]["content"]
    try:
        issues = verify(complete_report(raw, case), case, policy)
    except (ValueError, TypeError, RecursionError) as exc:
        issues = [{"code": "STRUCTURED_OUTPUT", "field": "report", "detail": str(exc)}]
    return {"case_id": case["case_id"], "raw": raw, "issues": issues,
            "passed": not issues, "done_reason": data.get("done_reason")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--kind", choices=("real", "controlled"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    lock = check_lock(args.seal)
    if lock["split"] != "dev":
        parser.error("use frozen Dev cases only")
    policy = load(args.seal / "policy.json")
    if policy["ollama_url"].rstrip("/") != "http://127.0.0.1:11434":
        parser.error("the prompt probe requires the local Ollama endpoint")
    if local_tags(policy["ollama_url"], policy["model"])["digest"] != lock["model"]["digest"]:
        parser.error("local model digest differs from the baseline")
    cases, baseline = results(args.seal, args.kind, args.run_dir)
    out = new_dir(args.out)
    packets = []
    with (out / "responses.jsonl").open("w", encoding="utf-8") as log:
        for case in cases:
            packet = probe_one(case, policy)
            packets.append(packet)
            log.write(canonical(packet) + "\n")
            log.flush()
            print(packet["case_id"], packet["passed"], flush=True)
    if local_tags(policy["ollama_url"], policy["model"])["digest"] != lock["model"]["digest"]:
        raise ValueError("local model changed during the probe")
    dump(out / "summary.json", {
        "scope": "Dev prompt-only probe. Model output passes automatic checks only.",
        "kind": args.kind,
        "n": len(packets),
        "initial_baseline_passed": sum(row["versions"]["check"]["status"] == "AUTO_PASSED" for row in baseline),
        "prompt_probe_passed": sum(row["passed"] for row in packets),
        "calls": len(packets),
        "normal_stops": sum(row["done_reason"] == "stop" for row in packets),
        "seal_sha": file_sha(args.seal / "LOCK.json"),
        "baseline_output_sha": file_sha(args.run_dir / "outputs.jsonl"),
        "probe_code_sha": file_sha(__file__),
    })


if __name__ == "__main__":
    main()
