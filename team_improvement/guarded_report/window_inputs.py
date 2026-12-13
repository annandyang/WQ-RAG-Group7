"""Reconstruct the nonrepresentative members of the frozen real Test groups."""
import argparse
from collections import Counter
import math
from pathlib import Path
import sys

from wqverify.bridge import author_repo
from wqverify.common import PARAMS, STATIONS, dump, file_sha, index_cases, load, new_dir, sha
from wqverify.facts import validate_case
from wqverify.grouping import continuous
from wqverify.protocol import check_lock


SCOPE = "frozen_test_nonrepresentative_windows"


def station_inputs(baseline, station, expected, np, station_data, extract):
    results = baseline / "results"
    path = baseline / "data" / "processed" / f"station_{station}.npz"
    score = results / f"scores_{station}.npz"
    detection = results / f"detection_{station}.json"
    weights = results / "models" / f"PatchTST_{station}.pt"
    inputs = {p.name: file_sha(p) for p in (path, score, detection, weights)}
    if inputs != expected:
        raise ValueError(f"{station}: source files differ from the frozen export")

    data = station_data.load(path)
    if str(data.station_id) != station or set(data.columns) != set(PARAMS):
        raise ValueError(f"{station}: saved station or parameters do not match")
    threshold = float(load(detection)["models"]["PatchTST"]["threshold"])
    with np.load(score, allow_pickle=False) as saved:
        scores = saved["PatchTST_test"].copy()
        labels = saved["labels"]
        predictions = saved["PatchTST_pred"]
    if (scores.shape != (len(data.test),) or predictions.shape != scores.shape
            or not math.isfinite(threshold) or not np.isfinite(scores).all()
            or not np.array_equal(labels, data.test_labels)
            or not np.array_equal(scores > threshold, predictions.astype(bool))):
        raise ValueError(f"{station}: score, threshold, prediction or label mismatch")
    alarms = extract(data, scores, threshold, top_n=len(scores), detector="PatchTST")
    indexed = {a["window_index"]: a for a in alarms}
    if set(indexed) != set(np.flatnonzero(scores > threshold)):
        raise ValueError(f"{station}: alarm extraction changed")
    return data, indexed, inputs


def materialize(data, anomaly, group_id, case_id, np):
    index = anomaly["window_index"]
    station = str(data.station_id)
    times = [str(t) for t in data.test_index[24 * index:24 * index + 96]]
    if not continuous(times) or not np.allclose(
            data.test_series[24 * index:24 * index + 96], data.test[index], rtol=0, atol=1e-7):
        raise ValueError(f"{station}/{index}: window and source records no longer align")
    if times[anomaly["peak_step"]] != anomaly["timestamp"]:
        raise ValueError(f"{station}/{index}: peak timestamp changed")
    return validate_case({
        "group_id": group_id, "case_id": case_id, "window_index": index,
        "station_id": station, "station_name": data.name, "timestamp": anomaly["timestamp"],
        "peak_step": anomaly["peak_step"], "query": anomaly["retrieval_query"],
        "split": "test", "kind": "real", "window_start": times[0], "window_end": times[-1],
        "observations": [
            {"parameter": p, "unit": PARAMS[p], "value": float(anomaly["parameters"][p]),
             "z": float(anomaly["deviations"][p]), "mean": float(data.mean[j]), "std": float(data.std[j])}
            for j, p in enumerate(data.columns)
        ],
        "detector": {"score": float(anomaly["reconstruction_error"]),
                     "threshold": float(anomaly["threshold"]), "severity": float(anomaly["severity_score"])},
        "evidence": [], "rules": [],
    })


def prepare(args):
    import numpy as np

    repo = author_repo(args.repo)
    from wqrag.config import WINDOW_SIZE, WINDOW_STRIDE
    from wqrag.explainer import extract_anomalies
    from wqrag.preprocessing import StationData

    if (WINDOW_SIZE, WINDOW_STRIDE) != (96, 24):
        raise ValueError("Frozen window dimensions changed")
    lock = check_lock(args.reference_seal)
    if lock["split"] != "test" or lock["real"] != 21:
        raise ValueError("Expected the original 21-group Test seal")
    retrieval_path = args.reference_seal / "retrieval_provenance.json"
    retrieval = load(retrieval_path)
    real_path = args.reference_seal / "real.json"
    representatives = index_cases(load(real_path))
    report_path = args.export_dir / "provenance.json"
    report = load(report_path)
    manifest_path = args.export_dir / "manifest.DRAFT.json"
    manifest = load(manifest_path)
    if (report != retrieval["input_provenance"] or not report["counts_match"]
            or sha(manifest) != report["manifest_sha"] or sha(manifest) != retrieval["group_sha"]
            or any(file_sha(repo / "wqrag" / name) != digest for name, digest in report["source_code"].items())):
        raise ValueError("Grouping, source or retrieved evidence provenance differs from the Test seal")
    groups = sorted((g for g in manifest if g["split"] == "test"),
                    key=lambda g: (g["station_id"], g["group_id"]))
    if len(groups) != 21 or {g["group_id"] for g in groups} != representatives.keys():
        raise ValueError("Frozen Test groups do not match the old representatives")
    if sum(len(g["members"]) for g in groups) != 144:
        raise ValueError("Frozen Test group membership count changed")

    cases, group_summary, sources = [], [], {}
    seen_windows, old_windows = set(), set()
    compared = ("station_id", "station_name", "timestamp", "window_index", "peak_step", "query",
                "split", "kind", "observations", "detector")
    for station in STATIONS:
        data, alarms, sources[station] = station_inputs(
            args.baseline, station, report["sources"][station], np, StationData, extract_anomalies)
        for group in (g for g in groups if g["station_id"] == station):
            group_id = group["group_id"]
            members = sorted(group["members"])
            rep = group["representative"]
            if rep not in members or any(i not in alarms or (station, i) in seen_windows for i in members):
                raise ValueError(f"{group_id}: missing or duplicate natural alert")
            rows = [materialize(data, alarms[i], group_id,
                                group_id if i == rep else f"{group_id}-W{i:04d}", np) for i in members]
            seen_windows.update((station, i) for i in members)
            old_windows.add((station, rep))
            observed_rep = next(row for row in rows if row["window_index"] == rep)
            if any(observed_rep[k] != representatives[group_id][k] for k in compared):
                raise ValueError(f"{group_id}: rebuilt representative differs from the sealed example")
            cases.extend(row for row in rows if row["window_index"] != rep)
            group_summary.append({"group_id": group_id, "station_id": station,
                                  "members": members, "member_count": len(members),
                                  "representative": rep, "selected_count": len(members) - 1})

    identities = index_cases(cases)
    selected_windows = {(c["station_id"], c["window_index"]) for c in cases}
    if (len(identities) != 123 or len(selected_windows) != 123
            or selected_windows & old_windows or selected_windows | old_windows != seen_windows):
        raise ValueError("Nonrepresentative cases do not partition the original Test windows")
    out = new_dir(args.out)
    dump(out / "candidates.json", cases)
    counts = Counter(c["station_id"] for c in cases)
    dump(out / "selection.json", {
        "scope": SCOPE, "dates": "Original frozen Test spans; this is a within-group sensitivity study",
        "counts": {"original_groups": 21, "original_windows": 144, "representatives_excluded": 21,
                   "groups_with_selected_windows": sum(g["selected_count"] > 0 for g in group_summary),
                   "selected": len(cases), "by_station": {station: counts[station] for station in STATIONS}},
        "groups": group_summary, "inputs": sources, "author_source_hashes": report["source_code"],
        "manifest_canonical_sha256": sha(manifest), "manifest_file_sha256": file_sha(manifest_path),
        "export_provenance_sha256": file_sha(report_path),
        "reference": {"lock_sha256": file_sha(args.reference_seal / "LOCK.json"),
                      "real_cases_sha256": file_sha(real_path),
                      "retrieval_provenance_sha256": file_sha(retrieval_path),
                      "representatives_matched": len(old_windows), "representative_overlap": 0},
        "preparer_sha256": file_sha(Path(__file__)),
        "training_performed": False, "llm_calls": 0,
        "candidates_sha256": file_sha(out / "candidates.json"),
    })
    print(f"Prepared {len(cases)} nonrepresentative windows from {len(groups)} frozen Test groups.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "baseline", "export-dir", "reference-seal", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    args.out = args.out.resolve()
    if sys.platform == "win32" and args.out.drive.upper() != "D:":
        parser.error("--out must be on D:")
    if args.out.exists():
        parser.error("--out must be a new directory")
    prepare(args)


if __name__ == "__main__":
    main()
