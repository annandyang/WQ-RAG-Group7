import json
import sys
import time
from pathlib import Path

from guarded_report.prompt_probe import probe_one
from wqverify.protocol import check_lock, local_tags


def generate(seal, out, model, subset):
    lock = check_lock(seal)
    policy = json.loads((seal / "policy.json").read_text())
    if policy["ollama_url"] != "http://127.0.0.1:11434":
        raise ValueError("Local Ollama required")
    policy["model"] = model
    digest = local_tags(policy["ollama_url"], model)["digest"]
    if model == "llama3:8b" and lock["model"]["digest"] != digest:
        raise ValueError("Unexpected model")
    path = out / (model.split(":")[0] + "_" + subset + ".jsonl")
    cases = json.loads((seal / (subset + ".json")).read_text())
    rows = [json.loads(s) for s in path.read_text().splitlines()] if path.exists() else []
    if any(r["digest"] != digest or r["case_id"] != cases[i]["case_id"] for i, r in enumerate(rows)):
        raise ValueError("Cannot resume different input")
    with path.open("a", encoding="utf-8") as log:
        for case in cases[len(rows):]:
            start = time.monotonic()
            item = probe_one(case, policy)
            item.update(model=model, digest=digest, seconds=round(time.monotonic() - start, 2))
            log.write(json.dumps(item) + "\n")
            log.flush()
            print(model, item["case_id"], item["done_reason"], item["seconds"], flush=True)


if __name__ == "__main__":
    folder, output = map(Path, sys.argv[1:])
    output.mkdir(exist_ok=True)
    generate(folder, output, "llama3:8b", "controlled")
    generate(folder, output, "mistral:7b", "controlled")
    generate(folder, output, "mistral:7b", "real")
