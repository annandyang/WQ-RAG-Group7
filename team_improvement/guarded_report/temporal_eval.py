"""Freeze local evidence and test new WQ-RAG reports on the archived Eagle Creek quarter."""

import argparse
from collections import Counter
import os
from pathlib import Path
import shutil
from time import perf_counter
from urllib.error import URLError

from wqverify.bridge import author_repo
from wqverify.common import canonical, dump, file_sha, index_cases, load, new_dir, sha, tree_sha
from wqverify.facts import validate_case
from wqverify.protocol import check_lock, local_tags

from .batch_checks import audit_report
from .local_explainer import assess_narrative
from .prompt_probe import probe_one
from .report import build_report


_SCOPE = "EAGLE_CREEK_2024Q1_TEMPORALLY_DISTINCT_SENSOR_SERIES"
_LOCAL_URL = "http://127.0.0.1:11434"


def retrieve(cases, repo, index, out, provenance):
    if tree_sha(index) != provenance["original_index_sha"]:
        raise ValueError("Expected the same frozen index as the original experiment")
    if not cases:
        return
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    author_repo(repo)
    from langchain_chroma import Chroma
    from wqrag.knowledge_base import embedding_model, make_retriever

    working = out / "index_copy"
    shutil.copytree(index, working)
    if tree_sha(working) != provenance["original_index_sha"]:
        raise ValueError("Frozen index changed while being copied")
    store = Chroma(persist_directory=str(working), collection_name=provenance["collection"],
                   embedding_function=embedding_model(device="cpu"),
                   collection_metadata={"hnsw:space": "cosine"})
    if store._collection.count() != provenance["chunks"]:
        raise ValueError("Frozen collection size changed")
    retriever = make_retriever(store, k=provenance["k"], fetch_k=provenance["fetch_k"],
                               lambda_mult=provenance["lambda"])
    for case in cases:
        for rank, item in enumerate(retriever.invoke(case["query"]), 1):
            metadata = {str(k): str(v) for k, v in item.metadata.items()}
            if metadata.get("source") in (None, "?", ""):
                raise ValueError("Unlocatable evidence")
            identifier = sha({"metadata": metadata, "text": item.page_content})[:24]
            case["evidence"].append({"source_id": metadata["source"], "chunk_id": identifier,
                                     "text": item.page_content, "metadata": metadata, "rank": rank})
        if len(case["evidence"]) != provenance["k"]:
            raise ValueError("Wrong number of frozen evidence passages")
        validate_case(case)
    if tree_sha(index) != provenance["original_index_sha"]:
        raise ValueError("Original knowledge index changed during preparation")


def prepare(args):
    lock = check_lock(args.reference_seal)
    if lock["split"] != "test":
        raise ValueError("Use the reference Test seal")
    selection = load(args.selection)
    cases = load(args.candidates)
    identities = index_cases(cases)
    selected = {group["group_id"] for group in selection["groups"] if group["selected"]}
    if (selection["scope"] != "eagle_q1_2024_temporal_holdout"
            or selection["station_id"] != "03353200"
            or selection["candidates_sha256"] != file_sha(args.candidates)
            or selection["counts"]["selected"] != len(cases) or selected != identities.keys()):
        raise ValueError("Candidate list disagrees with the fixed alert selection")
    if len(cases) > 8:
        raise ValueError("Comparison is capped at 8 preselected real groups")
    for case in cases:
        if (case["station_id"] != "03353200" or not "2024-01-01" <= case["timestamp"][:10] <= "2024-03-31"
                or case["kind"] != "real" or case["evidence"] or case["rules"]):
            raise ValueError("Expected unaugmented Eagle Creek 2024 Q1 cases")
        validate_case(case)
        scores = case["detector"]
        if scores["threshold"] != selection["threshold"] or scores["score"] <= selection["threshold"]:
            raise ValueError("Every selected window needs a natural alert under the original threshold")
    out = new_dir(args.out)
    policy = load(args.reference_seal / "policy.json")
    provenance = load(args.reference_seal / "retrieval_provenance.json")
    retrieve(cases, args.repo, args.index, out, provenance)
    dump(out / "cases.json", cases)
    dump(out / "policy.json", policy)
    dump(out / "freeze.json", {
        "scope": _SCOPE,
        "n": len(cases),
        "reference_seal_sha": file_sha(args.reference_seal / "LOCK.json"),
        "source_candidates_sha": file_sha(args.candidates),
        "selection_sha": file_sha(args.selection),
        "cases_sha": file_sha(out / "cases.json"),
        "policy_sha": file_sha(out / "policy.json"),
        "model_digest": lock["model"]["digest"],
        "index_digest": provenance["original_index_sha"],
        "implementation": {name: file_sha(Path(__file__).with_name(name)) for name in
                           ("temporal_eval.py", "local_explainer.py", "prompt_probe.py",
                            "batch_checks.py", "report.py")},
    })
    print(f"Frozen independent-date groups: {len(cases)}", flush=True)


def run(args):
    lock = load(args.packet / "freeze.json")
    cases = load(args.packet / "cases.json")
    policy = load(args.packet / "policy.json")
    if (lock["scope"] != _SCOPE or len(cases) != lock["n"] or len(cases) > 8
            or lock["cases_sha"] != file_sha(args.packet / "cases.json")
            or lock["policy_sha"] != file_sha(args.packet / "policy.json") or
            any(file_sha(Path(__file__).with_name(name)) != digest
                for name, digest in lock["implementation"].items())):
        raise ValueError("Temporal study inputs or implementation changed after freeze")
    if policy["ollama_url"].rstrip("/") != _LOCAL_URL:
        raise ValueError("Only local Ollama is supported")
    if cases and local_tags(_LOCAL_URL, policy["model"])["digest"] != lock["model_digest"]:
        raise ValueError("Local model differs from the reference")
    out = new_dir(args.out)
    stats, modes = Counter(), Counter()
    start = perf_counter()
    with (out / "local_outputs.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for case in cases:
            state, issues, packet = None, [], None
            try:
                packet = probe_one(case, policy)
                state, issues = assess_narrative(case, packet["raw"], policy)
            except (URLError, TimeoutError):
                stats["local_transport_failure"] += 1
            report = build_report(case, state, policy=policy)
            problems = audit_report(case, report)
            stats["independent_facts_pass"] += not problems
            stats[report["output_status"]] += 1
            if report["sections"]:
                modes[report["sections"]["cause"]["mode"]] += 1
            stats["normal_model_stop"] += bool(packet and packet["done_reason"] == "stop")
            handle.write(canonical({"case_id": case["case_id"], "report": report, "local_model": packet,
                                    "verifier_issues": issues, "fact_audit": problems}) + "\n")
            handle.flush()
            print(report["output_status"], problems, flush=True)
    if cases and local_tags(_LOCAL_URL, policy["model"])["digest"] != lock["model_digest"]:
        raise ValueError("Local model changed during the study")
    summary = {"scope": _SCOPE, "n": len(cases), "audit_counts": dict(stats),
               "cause_modes": dict(modes), "human_quality": "NOT_EVALUATED",
               "elapsed_seconds": round(perf_counter() - start, 2), "freeze": lock,
               "private_outputs_sha": file_sha(out / "local_outputs.jsonl")}
    dump(out / "summary.json", summary)
    print(summary["audit_counts"], summary["cause_modes"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    stages = (("prepare", prepare, ("candidates", "selection", "reference-seal", "repo", "index", "out")),
              ("run", run, ("packet", "out")))
    for name, action, options in stages:
        command = sub.add_parser(name)
        for flag in options:
            command.add_argument("--" + flag, type=Path, required=True)
        command.set_defaults(action=action)
    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
