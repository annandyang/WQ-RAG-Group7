"""Freeze fixed evidence for the nonrepresentative windows in the existing Test groups."""

import argparse
from collections import Counter
from pathlib import Path
import sys

from wqverify.common import STATIONS, dump, file_sha, index_cases, key_unique, load, new_dir, sha
from wqverify.facts import validate_case
from wqverify.protocol import check_lock

from .temporal_eval import retrieve


_SCOPE = "frozen_test_nonrepresentative_windows"
_GROUPS = 21
_MEMBERS = 144
_SELECTED = 123
_DIR = Path(__file__).parent
_PUBLISHED_IMPLEMENTATION = {
    "prompt_probe.py": "prompt_sha",
    "local_explainer.py": "generation_sha",
    "report.py": "report_sha",
}


def _validate_selection(selection, cases, manifest, representatives):
    groups = key_unique([g for g in manifest if g["split"] == "test"], lambda g: g["group_id"])
    selected_groups = key_unique(selection["groups"], lambda g: g["group_id"])
    by_id = index_cases(cases)
    if (selection["scope"] != _SCOPE or len(groups) != _GROUPS
            or groups.keys() != representatives.keys() or groups.keys() != selected_groups.keys()):
        raise ValueError("Selection does not contain exactly the sealed Test groups")
    expected = {}
    all_windows = set()
    groups_with_other_windows = 0
    for group_id, group in groups.items():
        members = sorted(group["members"])
        station = group["station_id"]
        if station not in STATIONS or not members or any(type(i) is not int or i < 0 for i in members):
            raise ValueError(f"{group_id}: invalid group membership")
        if len(members) != len(set(members)) or any((station, i) in all_windows for i in members):
            raise ValueError(f"{group_id}: duplicate group membership")
        all_windows.update((station, i) for i in members)
        rep = group["representative"]
        sealed = representatives[group_id]
        chosen = selected_groups[group_id]
        if (rep not in members or sealed["station_id"] != station or sealed["window_index"] != rep
                or chosen["station_id"] != station or chosen["members"] != members
                or chosen["representative"] != rep or chosen["member_count"] != len(members)
                or chosen["selected_count"] != len(members) - 1):
            raise ValueError(f"{group_id}: selection disagrees with membership or representative")
        groups_with_other_windows += len(members) > 1
        for i in members:
            if i != rep:
                expected[f"{group_id}-W{i:04d}"] = (group_id, station, i)
    by_station = Counter(c["station_id"] for c in cases)
    expected_counts = {
        "original_groups": _GROUPS,
        "original_windows": _MEMBERS,
        "representatives_excluded": _GROUPS,
        "groups_with_selected_windows": groups_with_other_windows,
        "selected": _SELECTED,
        "by_station": {station: by_station[station] for station in STATIONS},
    }
    if (len(all_windows) != _MEMBERS or len(expected) != _SELECTED or by_id.keys() != expected.keys()
            or selection["counts"] != expected_counts):
        raise ValueError("Selected windows do not form the sealed nonrepresentative partition")
    for case_id, (group_id, station, window_index) in expected.items():
        case = by_id[case_id]
        if (case["group_id"] != group_id or case["station_id"] != station
                or type(case["window_index"]) is not int or case["window_index"] != window_index
                or case["kind"] != "real" or case["split"] != "test"
                or case["evidence"] != [] or case["rules"] != []
                or not isinstance(case["query"], str) or not case["query"].strip()):
            raise ValueError(f"{case_id}: invalid candidate identity, query or evidence state")
        validate_case(case)
        detector = case["detector"]
        if (detector["threshold"] != representatives[group_id]["detector"]["threshold"]
                or detector["score"] <= detector["threshold"]):
            raise ValueError(f"{case_id}: candidate is not a natural alert under the sealed threshold")
    return expected_counts


def prepare(args):
    reference = args.reference_seal
    lock = check_lock(reference)
    if lock["split"] != "test" or lock["real"] != _GROUPS:
        raise ValueError("Expected the original 21-group Test seal")
    lock_sha = file_sha(reference / "LOCK.json")
    model_digest = lock["model"]["digest"]
    policy = load(reference / "policy.json")
    published = load(args.published_summary)
    prior = published["provenance"]
    implementation = {
        name: file_sha(_DIR / name) for name in (
            "window_evidence.py", "temporal_eval.py", "window_inputs.py",
            "batch_checks.py", *_PUBLISHED_IMPLEMENTATION,
        )
    }
    if (published["all"]["n"] != _GROUPS or prior["seal_sha"] != lock_sha
            or prior["model_digest"] != model_digest
            or any(implementation[name] != prior[key] for name, key in _PUBLISHED_IMPLEMENTATION.items())):
        raise ValueError("Test seal or V2 implementation differs from the published 21-group recheck")
    if (policy["model"] != lock["model"]["name"]
            or policy["ollama_url"].rstrip("/") != "http://127.0.0.1:11434"):
        raise ValueError("Expected the sealed local model policy")
    retrieval_path = reference / "retrieval_provenance.json"
    provenance = load(retrieval_path)
    if (provenance["chunks"], provenance["k"], provenance["fetch_k"], provenance["lambda"]) != (6450, 6, 20, 0.7):
        raise ValueError("Expected the original frozen MMR configuration")
    selection = load(args.selection)
    cases = load(args.candidates)
    manifest = load(args.manifest)
    representatives = index_cases(load(reference / "real.json"))
    inputs = {
        "candidates_sha": file_sha(args.candidates),
        "selection_sha": file_sha(args.selection),
        "group_manifest_sha": file_sha(args.manifest),
        "published_summary_sha": file_sha(args.published_summary),
        "reference_seal_sha": lock_sha,
        "reference_real_sha": file_sha(reference / "real.json"),
        "retrieval_provenance_sha": file_sha(retrieval_path),
    }
    source = provenance["input_provenance"]
    selected_reference = selection["reference"]
    if (selection["candidates_sha256"] != inputs["candidates_sha"]
            or selection["manifest_file_sha256"] != inputs["group_manifest_sha"]
            or not sha(manifest) == selection["manifest_canonical_sha256"] == provenance["group_sha"]
            or selected_reference["real_cases_sha256"] != inputs["reference_real_sha"]
            or selected_reference["lock_sha256"] != lock_sha
            or selected_reference["retrieval_provenance_sha256"] != inputs["retrieval_provenance_sha"]
            or selected_reference["representatives_matched"] != _GROUPS
            or selected_reference["representative_overlap"] != 0
            or selection["inputs"] != source["sources"]
            or selection["author_source_hashes"] != source["source_code"]
            or selection["preparer_sha256"] != implementation["window_inputs.py"]
            or any(file_sha(args.repo / "wqrag" / name) != digest
                   for name, digest in source["source_code"].items())):
        raise ValueError("Candidate source, grouping, or pipeline provenance differs from the seal")
    counts = _validate_selection(selection, cases, manifest, representatives)
    out = new_dir(args.out)
    retrieve(cases, args.repo, args.index, out, provenance)
    if any(len(case["evidence"]) != 6 for case in cases):
        raise ValueError("Every frozen case must have exactly six ordered evidence passages")
    if (file_sha(args.candidates) != inputs["candidates_sha"]
            or file_sha(args.selection) != inputs["selection_sha"]
            or file_sha(args.manifest) != inputs["group_manifest_sha"]
            or any(file_sha(_DIR / name) != digest for name, digest in implementation.items())):
        raise ValueError("Candidate input or pipeline code changed while retrieving evidence")
    dump(out / "cases.json", cases)
    dump(out / "policy.json", policy)
    dump(out / "freeze.json", {
        "scope": _SCOPE,
        "n": len(cases),
        "cases_sha": file_sha(out / "cases.json"),
        "policy_sha": file_sha(out / "policy.json"),
        "model_digest": model_digest,
        "implementation": implementation,
        "inputs": inputs,
        "archived_input_sha256": selection["inputs"],
        "author_source_sha256": source["source_code"],
        "retrieval": {
            "index_sha": provenance["original_index_sha"],
            "collection": provenance["collection"],
            "chunks": provenance["chunks"],
            "embedding": provenance["embedding"],
            "k": provenance["k"],
            "fetch_k": provenance["fetch_k"],
            "lambda": provenance["lambda"],
        },
        "counts": counts,
        "llm_calls": 0,
    })
    print(f"Frozen {len(cases)} nonrepresentative windows with six evidence passages each.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidates", "selection", "reference-seal", "manifest", "repo", "index", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--published-summary", type=Path, default=_DIR / "real_recheck_20261213.json")
    args = parser.parse_args()
    args.out = args.out.resolve()
    if sys.platform == "win32" and args.out.drive.upper() != "D:":
        parser.error("--out must be on D:")
    if args.out.exists():
        parser.error("--out must be a new directory")
    prepare(args)


if __name__ == "__main__":
    main()
