#!/usr/bin/env python
"""Build the final factual WQ-RAG reproduction report after all stages finish.

This helper reads and verifies completed artifacts; it never trains, generates
LLM answers, retrieves network content, changes the author code, or fabricates
missing results. Run finalize_full_reproduction.py before invoking this file.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
COMMIT = "a844eeac24de096ee065ec682b517ebb1e2cd82d"
SITES = ("01646500", "03353200", "11447650", "14211010")
MODELS = ("PatchTST", "LSTM-AE", "IF", "OC-SVM")
REFERENCE_ID = {"01646500": "01646500", "03353200": "03351000",
                "11447650": "11447650", "14211010": "14211010"}
NAMES = {"01646500": "Potomac River", "03353200": "Eagle Creek (supplement site)",
         "11447650": "Sacramento River", "14211010": "Clackamas River"}
TABLES = {
    1: "table1_stations.csv", 3: "table3_detection_performance.csv",
    4: "table4_explanation_quality.csv", 5: "table5_ablation.csv",
    6: "table6_llm_comparison.csv", 7: "table7_extreme_events.csv",
}
FIGURE_TITLES = {
    "fig01_station_map": "fig01 station map",
    "fig03_detection_performance": "fig03 detection performance",
    "fig04_training_curves": "fig04 training curves",
    "fig05_reconstruction_error": "fig05 reconstruction error",
    "fig06_timeseries": "fig06 timeseries",
    "fig07_explanation_quality": "fig07 explanation quality",
    "fig08_llm_comparison": "fig08 llm comparison",
    "fig09_confusion_matrices": "fig09 confusion matrices",
    "fig10_best_model": "fig10 best model",
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def file_required(path):
    path = Path(path).resolve()
    require(path.is_file() and path.stat().st_size > 0,
            "Required completed artifact is absent or empty: " + str(path))
    return path


def load(path):
    return json.loads(file_required(path).read_text(encoding="utf-8-sig"))


def rows(path):
    with file_required(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def sha(path):
    result = hashlib.sha256()
    with file_required(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def inside(path, directory):
    path, directory = Path(path).resolve(), Path(directory).resolve()
    require(path.is_relative_to(directory), "Artifact path escapes its directory: " + str(path))
    return path


def actual_path(value, base):
    p = Path(value)
    return p.resolve() if p.is_absolute() else (base / p).resolve()


def same(a, b):
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=1e-8, abs_tol=1e-10)


def number(value, optional=False):
    if value is None or str(value).strip().lower() in ("", "nan", "none", "null"):
        require(optional, "A required numeric result is absent")
        return None
    out = float(value)
    require(math.isfinite(out), "Non-finite numeric result: " + str(value))
    return out


def fmt(value, digits=3):
    v = number(value, optional=True)
    return "Unavailable" if v is None else f"{v:.{digits}f}"


def cell(value):
    return str(value).replace("|", "/").replace("\n", " ")


def table(headers, data):
    return "\n".join(
        ["| " + " | ".join(map(cell, headers)) + " |",
         "| " + " | ".join("---" for _ in headers) + " |"] +
        ["| " + " | ".join(cell(v) for v in row) + " |" for row in data]
    )


def link(path, label, directory):
    p = file_required(path)
    rel = os.path.relpath(p, directory).replace("\\", "/").replace(" ", "%20")
    return f"[{label}]({rel})"


def pick(obj, paths):
    for path in paths:
        value = obj
        for key in path:
            if not isinstance(value, dict) or key not in value:
                break
            value = value[key]
        else:
            return value
    raise RuntimeError("Required evidence field is absent: " +
                       " / ".join(".".join(p) for p in paths))


def atomic_text(path, text):
    path = Path(path)
    inside(path, ROOT)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def auc_from_scores(y, scores, np):
    positive = int((y == 1).sum())
    negative = len(y) - positive
    if not positive or not negative:
        return None
    order = np.argsort(scores, kind="mergesort")
    _, starts, counts = np.unique(scores[order], return_index=True, return_counts=True)
    ranks = np.empty(len(scores), dtype=float)
    ranks[order] = np.repeat(starts + (counts + 1) / 2.0, counts)
    return float((ranks[y == 1].sum() - positive * (positive + 1) / 2) /
                 (positive * negative))


def verify_vectors(run, sid, detection_rows, np):
    det_path = run / f"results/detection_{sid}.json"
    det = load(det_path)
    require(det["station_id"] == sid, "Detector station identity mismatch")
    with np.load(file_required(run / f"data/processed/station_{sid}.npz"),
                 allow_pickle=False) as processed:
        labels = np.asarray(processed["test_labels"], dtype=int)
        derived = (np.abs(processed["test"]).max(axis=(1, 2)) > 3.0).astype(int)
        require(np.array_equal(labels, derived), sid + ": independent 3-sigma labels differ")
        index = processed["test_index"].astype("datetime64[ns]")
        require(len(labels) > 0 and not np.isnat(index).any(),
                sid + ": invalid test timestamp evidence")
        starts = np.arange(len(labels)) * 24
        require(int(starts[-1]) + 96 <= len(index),
                sid + ": timestamps do not cover the original 96/24 windows")
        bad_steps = np.diff(index).astype("timedelta64[ns]").astype(np.int64) != 900_000_000_000
        affected_indices = [i for i, start in enumerate(starts)
                            if bool(bad_steps[int(start):int(start) + 95].any())]
        affected = len(affected_indices)
        spans = (index[starts + 95] - index[starts]).astype("timedelta64[ns]").astype(np.int64)
        continuity = {"total": len(labels), "affected": affected,
                      "max_first_to_last_hours": float(spans.max() / 3_600_000_000_000),
                      "normal_first_to_last_hours": 23.75,
                      "affected_indices": affected_indices,
                      "span_hours_by_window": (spans / 3_600_000_000_000).tolist()}
    with np.load(file_required(run / f"results/scores_{sid}.npz"),
                 allow_pickle=False) as saved:
        require(np.array_equal(labels, saved["labels"]), sid + ": score labels differ")
        require(len(labels) == int(det["n_test"]), sid + ": detector test length differs")
        for model in MODELS:
            pred = saved[model + "_pred"]
            require(pred.shape == labels.shape and np.isin(pred, (0, 1)).all(),
                    sid + "/" + model + ": invalid predictions")
            tp = int(((labels == 1) & (pred == 1)).sum())
            fp = int(((labels == 0) & (pred == 1)).sum())
            fn = int(((labels == 1) & (pred == 0)).sum())
            tn = int(((labels == 0) & (pred == 0)).sum())
            measured = {
                "TP": tp, "FP": fp, "FN": fn, "TN": tn,
                "Precision": tp / (tp + fp) if tp + fp else 0.0,
                "Recall": tp / (tp + fn) if tp + fn else 0.0,
                "F1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
                "CSI": tp / (tp + fp + fn) if tp + fp + fn else 0.0,
            }
            if model in ("PatchTST", "LSTM-AE"):
                score = saved[model + "_test"]
                require(score.shape == labels.shape and np.isfinite(score).all(),
                        sid + "/" + model + ": invalid continuous score vector")
                measured["AUC"] = auc_from_scores(labels, score, np)
            else:
                measured["AUC"] = None
            csv_row = detection_rows[(sid, model)]
            for key, value in measured.items():
                require(key in det["models"][model] and same(value, det["models"][model][key]),
                        f"{sid}/{model}: vector-derived {key} differs from detector JSON")
                csv_value = number(csv_row.get(key), optional=key == "AUC")
                require(same(value, csv_value),
                        f"{sid}/{model}: vector-derived {key} differs from Table3")
    return len(labels), int(labels.sum()), det, continuity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, default=ROOT / "runs/full_reproduction_20261202")
    parser.add_argument("--data-audit", type=Path, default=ROOT / "DATA_REPRODUCTION_AUDIT.json")
    parser.add_argument("--baseline-root", type=Path,
                        default=ROOT / "runs/baseline_14211010_2021-01-01_2024-12-31_e100")
    args = parser.parse_args()
    run = inside(args.run_root, ROOT)
    require(ROOT.drive.upper() == "D:" and run.drive.upper() == "D:",
            "This task's reports must remain on D:")
    # No output file is written until every mandatory artifact below is verified.
    validation_path = run / "results/final_validation.json"
    audit_path = run / "provenance/final_audit.json"
    validation, audit = load(validation_path), load(audit_path)
    require(audit.get("status") in ("validated", "validated_with_shortfalls"),
            "Final audit has not passed: " + str(audit.get("status")))
    require(audit.get("checks") and all(c.get("passed") is True for c in audit["checks"]),
            "A final audit check failed")
    require(audit.get("weights_forward_verified") is True and
            audit.get("gpu_weight_forward_verified") is True and
            audit.get("cpu_decision_forward_verified") is True and
            audit.get("cpu_continuous_score_agreement_verified") is False,
            "Final audit has not applied the truthful V2 GPU/CPU evidence contract")
    require(set(audit.get("available_station_ids", [])) == set(SITES) and
            not audit.get("missing_station_ids"), "Four author-used station runs are not complete")
    require(set(validation.get("detectors", {})) == set(SITES) and
            not validation.get("unavailable_author_supplement_stations"),
            "final_validation does not cover all four author-used sites")
    require(validation.get("explicit_supplement_mapping") == {"03351000": "03353200"},
            "Explicit main-text/supplement station mapping is absent")
    require(validation.get("source_files_verified") == 61,
            "Expected original 61-source-file verification")

    weight_proof_path = run / "provenance/cpu_weight_forward_verification.json"
    weight_proof = load(weight_proof_path)
    require(weight_proof.get("status") == "completed_with_numerical_differences" and
            weight_proof.get("exit_code") == 0 and
            weight_proof.get("observed_worker_exit_code") == 0,
            "CPU V2 audit did not finish cleanly with its numerical differences disclosed")
    require(weight_proof["source_commit"] == COMMIT and
            weight_proof["source_files_verified"] == 61 and
            weight_proof["metrics_verified"] == 16 and weight_proof["models_tested"] == 8 and
            weight_proof["device"] == "cpu" and weight_proof["sanity_checks_passed"] is True,
            "Independent CPU structure/classification/metric audit is incomplete")
    require(same(weight_proof["rtol"], 1e-4) and same(weight_proof["atol"], 1e-6) and
            weight_proof["strict_numeric_tolerance_passed"] is False,
            "Original CPU tolerance failure must be preserved, not silently relaxed")
    model_records = weight_proof["model_records"]
    model_keys = {(sid, model) for sid in SITES for model in ("PatchTST", "LSTM-AE")}
    require(len(model_records) == 8 and
            {(r["station_id"], r["model"]) for r in model_records} == model_keys,
            "CPU audit does not cover the eight actual checkpoints")
    cpu_numeric_passed = sum(r["allclose"] is True for r in model_records)
    cpu_pred_equal = sum(r["cpu_predictions_with_saved_threshold_equal"] is True
                         for r in model_records)
    require(cpu_numeric_passed == weight_proof["models_verified"] and cpu_numeric_passed < 8,
            "CPU numerical tolerance results are inconsistent")
    require(cpu_pred_equal == weight_proof["classification_exact_models"] == 8 and
            weight_proof["classification_disagreement_windows"] == 0,
            "CPU threshold classifications differ from the saved GPU predictions")
    for record in model_records:
        for key in ("TP", "FP", "FN", "TN", "Precision", "Recall", "F1", "CSI", "Accuracy"):
            require(same(record["cpu_metrics_with_saved_threshold"][key],
                         record["stored_gpu_metrics"][key]),
                    "CPU class-based metric differs: " + record["station_id"] + "/" + key)
    require(len(weight_proof["metrics"]) == 16 and
            {(m["station_id"], m["model"]) for m in weight_proof["metrics"]} ==
            {(sid, model) for sid in SITES for model in MODELS} and
            all(m["passed"] is True for m in weight_proof["metrics"]),
            "Independent 16 saved-vector metric checks did not pass")
    cpu_max_abs = max(number(r["max_abs_difference"]) for r in model_records)
    cpu_max_auc_delta = max(number(r["auc_absolute_difference"]) for r in model_records)
    initial_failed_proof_paths = sorted((run / "provenance").glob(
        "cpu_weight_forward_verification.initial_strict_failed_*.json"))
    require(initial_failed_proof_paths and
            all(load(q).get("status") == "failed" for q in initial_failed_proof_paths),
            "The initial strict CPU failure evidence has not been preserved")

    gpu_proof_path = run / "provenance/gpu_weight_forward_verification.json"
    gpu_proof = load(gpu_proof_path)
    require(gpu_proof.get("status") == "verified" and
            gpu_proof.get("parent_observed_exit_code") == 0 and
            gpu_proof.get("observed_worker_exit_code") == 0 and
            gpu_proof["device"] == "cuda",
            "Same-GPU strict checkpoint replay has not exited successfully")
    require(gpu_proof["source_commit"] == COMMIT and
            gpu_proof["source_files_verified"] == 61 and
            gpu_proof["models_tested"] == gpu_proof["models_verified"] == 8 and
            gpu_proof["classification_disagreement_windows"] == 0 and
            gpu_proof["all_input_hashes_unchanged"] is True and
            gpu_proof["all_gpu_score_arrays_bitwise_equal"] is True,
            "Same-GPU checkpoint replay is incomplete")
    require(sha(ROOT / "verify_detector_artifacts.py") == weight_proof["helper_sha256"] and
            sha(ROOT / "verify_gpu_detector_artifacts.py") == gpu_proof["controller_script_sha256"],
            "A current formal CPU/GPU proof does not match its live verification helper")
    historical_helper_hashes = {load(q)["helper_sha256"] for q in initial_failed_proof_paths}
    historical_helper_snapshots = sorted(ROOT.glob("verify_detector_artifacts.initial_strict_*.py"))
    historical_helper_match_available = all(
        any(sha(q) == expected for q in historical_helper_snapshots)
        for expected in historical_helper_hashes)
    historical_evidence = audit["initial_failed_cpu_evidence"]
    historical_evidence = [historical_evidence] if isinstance(historical_evidence, dict) else historical_evidence
    require(historical_evidence and all(
        e["matching_helper_snapshot_available"] == historical_helper_match_available
        for e in historical_evidence),
        "Historical failed-helper snapshot limitation is not consistently disclosed")
    gpu_records = gpu_proof["model_records"]
    require(len(gpu_records) == 8 and
            {(r["station_id"], r["model"]) for r in gpu_records} == model_keys,
            "GPU replay does not cover all eight checkpoints")
    for record in gpu_records:
        require(record["allclose"] is True and record["array_equal"] is True and
                same(record["rtol"], 1e-5) and same(record["atol"], 1e-7) and
                number(record["max_absolute_difference"]) == 0.0 and
                number(record["max_relative_difference"]) == 0.0 and
                record["prediction_class_difference_count"] == 0,
                "Same-GPU strict replay is not exactly equal for all actual test windows")
    required_forward_paths = {
        run / f"results/models/{model}_{sid}.pt"
        for sid in SITES for model in ("PatchTST", "LSTM-AE")}
    required_forward_paths |= {
        run / tail for sid in SITES for tail in
        (f"data/processed/station_{sid}.npz", f"results/scores_{sid}.npz",
         f"results/detection_{sid}.json")}
    required_forward_paths |= {run / f"data/raw/station_{sid}.csv" for sid in SITES}
    for proof_name, proof in (("CPU", weight_proof), ("GPU", gpu_proof)):
        proof_paths = set()
        for item in proof["artifact_hashes"]:
            path = inside(actual_path(item["path"], run), run)
            require(path.stat().st_size == int(item["bytes"]) and sha(path) == item["sha256"],
                    proof_name + " verified artifact changed: " + str(path))
            require(path not in proof_paths, proof_name + " proof contains duplicate artifact paths")
            proof_paths.add(path)
        require(proof_paths == required_forward_paths and len(proof_paths) == 24,
                proof_name + " proof must cover the same exact24 raw/processed/weight/score/metric files")
        require(proof["source_manifest_sha256"] == sha(ROOT / "source_tree_manifest.json"),
                proof_name + " proof refers to a different author source manifest")
    native_warning_path = run / "provenance/native_shutdown_warning.json"
    native_warning = load(native_warning_path)
    require(native_warning["verification_policy_version"] == 2 and
            native_warning["hex_code"].lower() == "0xc0000409" and
            native_warning["native_cause_resolved"] is False and
            native_warning["all_detector_artifacts_persisted_before_exit"] is True and
            native_warning["checkpoint_replay_exit_code"] == 0 and
            native_warning["gpu_replay_all_eight_exact_zero_difference"] is True and
            native_warning["gpu_replay_parent_observed_exit_code"] == 0 and
            native_warning["cpu_continuous_scores_pass_original_strict_tolerance"] is False and
            native_warning["cpu_independent_classification_exact_models"] == 8 and
            native_warning["cpu_worker_observed_exit_code"] == 0 and
            native_warning["strict_initial_cpu_proof_preserved"] is True,
            "V2 native-exit evidence is inconsistent or claims an unproved cause fix")
    for key, path in (("cpu_weight_forward_verification", weight_proof_path),
                      ("gpu_weight_forward_verification", gpu_proof_path)):
        require(audit[key]["sha256"] == sha(path),
                "Final audit cites a stale CPU/GPU proof: " + key)
    native_diagnosis_path = run / "provenance/native_runtime_diagnosis.json"
    native_diagnosis = load(native_diagnosis_path)
    require(native_diagnosis["status"] == "complete" and
            native_diagnosis["native_fail_fast_reproduced"] is True and
            native_diagnosis["no_main_processes_or_model_outputs_touched"] is True,
            "Read-only native runtime diagnosis evidence is absent")

    manifest_path = ROOT / "source_tree_manifest.json"
    manifest = load(manifest_path)
    require(manifest["commit_sha"] == COMMIT, "Unexpected author commit")
    source_count = 0
    for entry in manifest["entries"]:
        if entry["type"] != "blob":
            continue
        p = file_required(ROOT / "source/WQ-RAG-master" / entry["path"])
        raw = p.read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(actual == entry["sha"], "Author source changed: " + entry["path"])
        source_count += 1
    require(source_count == 61, "Source manifest blob count differs")
    require(audit.get("source_commit") == COMMIT and len(audit["source_files"]) == 61 and
            all(x["matched"] for x in audit["source_files"]), "Final source audit differs")

    artifact_entries = audit.get("artifact_hashes", [])
    require(artifact_entries, "The completed final audit contains no artifact hashes")
    hashed_paths = set()
    for entry in artifact_entries:
        p = inside(actual_path(entry["path"], run), run)
        require(p.stat().st_size == int(entry["bytes"]) and sha(p) == entry["sha256"],
                "Final artifact changed after audit: " + str(p))
        hashed_paths.add(p)
    required_table_paths = {n: run / "results/tables" / f for n, f in TABLES.items()}
    for p in [validation_path, *required_table_paths.values(),
              run / "results/explanations/generation_scope.json",
              run / "results/explanations/comparison_scope.json",
              run / "results/tables/table6_paired_differences.csv",
              run / "results/tables/explanation_scores_all.csv"]:
        require(file_required(p) in hashed_paths,
                "Required result is missing from final artifact hashes: " + str(p))
    tables = {n: rows(p) for n, p in required_table_paths.items()}
    input_table_path = run / "results/tables/table2_input_parameters.csv"
    input_json_path = run / "results/tables/table2_input_parameters.json"
    config_path = run / "results/tables/actual_run_config.json"
    hyperparameter_path = run / "results/tables/actual_hyperparameters.csv"
    configuration_files = (input_table_path, input_json_path, config_path, hyperparameter_path)
    configuration_entries = {actual_path(e["path"], run): e
                             for e in audit["configuration_artifacts"]}
    for path in configuration_files:
        require(file_required(path) in hashed_paths and path in configuration_entries and
                sha(path) == configuration_entries[path]["sha256"] and
                path.stat().st_size == int(configuration_entries[path]["bytes"]),
                "An actual input/configuration artifact is missing or stale: " + str(path))
    input_parameters = rows(input_table_path)
    require(len(input_parameters) == 5 and
            {r["USGS_Code"] for r in input_parameters} ==
            {"00010", "00095", "00300", "00400", "63680"},
            "Actual Table2 does not retain all five original parameter codes")
    run_config = load(config_path)
    require(run_config["snapshot_kind"] == "actual imported runner configuration" and
            run_config["source_commit"] == COMMIT and
            run_config["config_source_sha256"] == sha(ROOT / "source/WQ-RAG-master/wqrag/config.py"),
            "Actual configuration snapshot is not tied to the original source")
    configuration = run_config["configuration"]
    from urllib.parse import urlparse
    local_ollama_url = configuration["OLLAMA_BASE_URL"]
    require(urlparse(local_ollama_url).hostname in ("127.0.0.1", "localhost", "::1") and
            urlparse(local_ollama_url).scheme == "http",
            "The actual LLM endpoint is not the documented local loopback HTTP service")
    require(len(tables[1]) == 4 and {r["USGS_ID"] for r in tables[1]} == set(SITES),
            "Actual Table1 must contain the four actual IDs")
    detection_rows = {(r["station_id"], r["Model"]): r for r in tables[3]}
    require(len(tables[3]) == 16 and set(detection_rows) ==
            {(s, m) for s in SITES for m in MODELS}, "Actual Table3 is not 16 unique model/site rows")

    data_audit_path = file_required(args.data_audit)
    data_audit = load(data_audit_path)
    require(data_audit["source_commit_sha"] == COMMIT and
            int(data_audit["source_blobs_reverified"]) == 61 and
            int(data_audit["validated_monthly_responses"]) == 192 and
            set(data_audit["stations"]) == set(SITES),
            "The independent 192-month/four-station data audit is incomplete")
    require(data_audit.get("causal_ground_truth_available") is False,
            "Data audit must distinguish statistical from causal labels")
    eagle_audit_path = file_required(actual_path(data_audit["eagle_timeseries_audit"], ROOT))
    eagle_audit = load(eagle_audit_path)
    require(eagle_audit["station_id"] == "03353200", "Eagle multi-series audit identity differs")
    continuity_audit_path = run / "provenance/test_window_timestamp_continuity_audit.json"
    continuity_audit = load(continuity_audit_path)
    require(continuity_audit["source_commit_sha"] == COMMIT,
            "Window-continuity evidence refers to another source version")
    continuity_records = {r["station_id"]: r for r in continuity_audit["stations"]}
    require(set(continuity_records) == set(SITES), "Continuity audit is missing a station")
    for record in continuity_records.values():
        for item in record["input_hashes"]:
            path = inside(actual_path(item["path"], run), run)
            require(path.stat().st_size == int(item["bytes"]) and sha(path) == item["sha256"],
                    "Window-continuity audit input changed: " + str(path))
    import numpy as np
    detections, label_counts, environments, continuity_by_site = {}, {}, {}, {}
    for sid in SITES:
        n, positive, det, continuity = verify_vectors(run, sid, detection_rows, np)
        continuity_by_site[sid] = continuity
        ct = continuity_records[sid]
        require(continuity["total"] == ct["test_window_count"] and
                continuity["affected"] == ct["windows_crossing_non_15_minute_interval"] and
                same(continuity["max_first_to_last_hours"], ct["maximum_actual_window_span_hours"]),
                sid + ": independent NPZ continuity counts differ from the recorded audit")
        detections[sid] = det
        label_counts[sid] = (n, positive)
        da = data_audit["stations"][sid]
        require(int(da["window_counts"]["test"]) == n and
                int(da["positive_window_counts"]["test"]) == positive,
                sid + ": independent data audit counts disagree")
        require(validation["detectors"][sid]["all_four_metrics_recomputed_equal"] is True,
                sid + ": driver independent recomputation is absent")
        env = load(run / f"results/training_environment_{sid}.json")
        require(env["device"] == "cuda" and env["source_commit"] == COMMIT,
                sid + ": final CUDA training environment is absent")
        environments[sid] = env
    environment_keys = {(x["torch"], x["cuda"], x["gpu"]) for x in environments.values()}
    require(len(environment_keys) == 1, "Final station models use mixed runtime versions")
    torch_version, cuda_version, gpu_name = next(iter(environment_keys))

    gpu_environment_path = run / "provenance/gpu_environment.json"
    gpu_environment = load(gpu_environment_path)
    require((gpu_environment["torch"], gpu_environment["cuda"], gpu_environment["gpu"]) ==
            (torch_version, cuda_version, gpu_name) and
            gpu_proof["runtime"]["torch_version"] == torch_version and
            gpu_proof["runtime"]["cuda_version"] == cuda_version and
            "RTX 4060 Laptop" in gpu_name,
            "Runtime report differs from the actual local GPU experiment environment")
    passed = pick(gpu_environment, [("tests", "passed"), ("tests", "passed_count"),
                                  ("upstream_tests", "passed"), ("pytest", "passed"),
                                  ("test_count",), ("tests_passed",)])
    exit_code = pick(gpu_environment, [("tests", "exit_code"), ("upstream_tests", "exit_code"),
                                     ("pytest", "exit_code"), ("tests_exit_code",), ("exit_code",)])
    test_command = pick(gpu_environment, [("tests", "command"), ("upstream_tests", "command"),
                                        ("pytest", "command"), ("test_command",), ("command",)])
    require(int(passed) == 14 and int(exit_code) == 0 and bool(test_command),
            "Fresh original 14-test run did not pass")
    test_log_path = run / "provenance/gpu_environment_tests_torch215.txt"
    test_log = file_required(test_log_path).read_text(encoding="utf-8-sig")
    test_match = re.search(r"\b14 passed(?: in ([0-9.]+)s)?", test_log)
    require(test_match is not None and test_match.group(1) is not None and not re.search(r"\b[1-9][0-9]* (failed|errors?)\b", test_log),
            "Fresh original test log is not a clean 14-pass result")

    snapshot_path, kb_index_path = run / "provenance/kb_snapshot.json", run / "provenance/kb_index.json"
    snapshot, kb = load(snapshot_path), load(kb_index_path)
    require(snapshot["document_count"] == kb["document_count"] == 25 and
            snapshot["snapshot_sha256"] == kb["snapshot_sha256"],
            "Frozen knowledge-base identity differs")
    identity = hashlib.sha256(json.dumps(snapshot["files"], sort_keys=True).encode()).hexdigest()
    require(identity == snapshot["snapshot_sha256"], "KB inventory hash differs")
    for entry in snapshot["files"]:
        p = inside(actual_path(entry["path"], run), run / "knowledge_base")
        require(p.stat().st_size == int(entry["bytes"]) and sha(p) == entry["sha256"],
                "KB source changed: " + str(p))
    require(audit["knowledge_base"]["documents"] == 25 and
            audit["knowledge_base"]["indexed_chunks"] == kb["indexed_chunks"],
            "KB index and final audit disagree")
    require(int(kb["indexed_chunks"]) > 0, "No indexed KB chunks")
    chroma_probe_path = run / "provenance/chroma_unicode_probe.json"
    chroma_probe = load(chroma_probe_path)
    require(isinstance(chroma_probe, list) and len(chroma_probe) == 4,
            "The paired Chroma path probe is incomplete")
    probe_rows = {(r["path_type"], r["stage"]): r for r in chroma_probe}
    require(set(probe_rows) == {("unicode", "write"), ("unicode", "read"),
                                ("ascii", "write"), ("ascii", "read")},
            "Chroma probe does not contain both write/reopen pairs")
    unicode_write = probe_rows[("unicode", "write")]
    ascii_write, ascii_read = probe_rows[("ascii", "write")], probe_rows[("ascii", "read")]
    require(unicode_write["exit_code"] == 0 and
            probe_rows[("unicode", "read")]["exit_code"] != 0 and
            ascii_write["exit_code"] == ascii_read["exit_code"] == 0,
            "Observed Unicode/ASCII Chroma reopen outcomes do not support the workaround")
    unicode_payload = json.loads(unicode_write["stdout"])
    ascii_payload = json.loads(ascii_read["stdout"])
    require(unicode_payload["count"] == ascii_payload["count"] == 1200 and
            not unicode_payload["bin_files"] and ascii_payload["bin_files"] and
            ascii_payload["query"],
            "The paired 1200-vector path probe evidence is incomplete")
    vector_path = Path(kb["vector_store_path"]).resolve()
    expected_vector_path = Path("D:/WQRAG_Runtime/chroma") / hashlib.sha256(
        str(run).encode("utf8")).hexdigest()[:16]
    require(kb["windows_ascii_path_workaround"] is True and
            kb["compatibility_evidence"] == "provenance/chroma_unicode_probe.json" and
            vector_path == expected_vector_path.resolve() and vector_path.drive.upper() == "D:" and
            str(vector_path).isascii() and vector_path.is_dir() and
            any(vector_path.rglob("*.bin")),
            "Actual frozen index is not present at the documented D: ASCII runtime location")
    failed_index_path = run / "chroma_db"
    require(failed_index_path.is_dir(), "The original failed Unicode index has not been preserved")
    require(Path(configuration["CHROMA_DB_DIR"]).resolve() == vector_path and
            configuration["EMBEDDING_MODEL"] == kb["embedding"],
            "Runtime path workaround changed the recorded model or index configuration")
    require(audit["knowledge_base"]["vector_store_path"] == str(vector_path) and
            audit["knowledge_base"]["windows_ascii_path_workaround"] is True,
            "Final audit did not inspect the actual external ASCII index")
    vector_hash_entries = audit["vector_store_artifact_hashes"]
    require(vector_hash_entries, "Final audit has no hashes for the external persistent index")
    vector_files = set()
    for item in vector_hash_entries:
        path = inside(Path(item["path"]), vector_path)
        require(path not in vector_files and
                path.stat().st_size == int(item["bytes"]) and sha(path) == item["sha256"],
                "External vector-store artifact changed after final audit: " + str(path))
        vector_files.add(path)
    require(any(path.suffix == ".bin" for path in vector_files) and
            any(path.name.endswith(".sqlite3") for path in vector_files),
            "External index hash inventory omits HNSW bins or SQLite")
    ollama_runtime_path = run / "provenance/ollama_gpu_runtime_llama3.json"
    ollama_runtime = load(ollama_runtime_path)
    llama_resident = [m for m in ollama_runtime["models"] if m["name"] == "llama3:8b"]
    require(len(llama_resident) == 1 and int(llama_resident[0]["size_vram"]) > 0,
            "Actual local Llama GPU-residency evidence is absent")
    llama_vram_bytes = int(llama_resident[0]["size_vram"])
    reg_path = run / "provenance/reg_tech_sources.json"
    cases_path = run / "provenance/case_study_sources.json"
    reg, cases = load(reg_path), load(cases_path)
    reg_entries = {int(d["manifest_id"]): d for d in reg["entries"]}
    case_entries = cases["documents"]
    require(len(case_entries) == 10 and set(reg_entries) == set(range(1, 10)),
            "KB source provenance is incomplete")
    for d in [*reg_entries.values(), *case_entries]:
        value = d.get("absolute_path", d.get("path"))
        p = actual_path(value, run)
        require(sha(p) == d["sha256"], "KB acquisition provenance hash differs: " + str(p))
    proxies = [d for d in case_entries if d["acquisition_form"] == "summary_proxy"]
    preprints = [d for d in case_entries if "preprint" in d.get("version", "").lower()]
    require(len(proxies) == 4 and len(preprints) == 1,
            "Case-source forms changed; review report wording before release")

    generation_path = run / "results/explanations/generation_scope.json"
    comparison_path = run / "results/explanations/comparison_scope.json"
    generation, comparison = load(generation_path), load(comparison_path)
    require(generation["no_padding_or_threshold_change"] is True and comparison["no_padding"] is True,
            "Actual generation scope is not explicitly unpadded")
    generation_by_site = {s["station"]: s for s in generation["stations"]}
    generated, peak_counts, selected_continuity = {}, {}, {}
    for sid in SITES:
        rr = load(run / f"results/explanations/explanations_{sid}.json")
        require(all(r.get("explanation", "").strip() and not r["explanation"].startswith("Error")
                    for r in rr), sid + ": failed or empty explanation")
        require(len(rr) <= 50 and len(rr) == audit["stations"][sid]["actual_explanations"],
                sid + ": explanation count disagreement")
        peaks = len({r["timestamp"] for r in rr})
        require(peaks == audit["stations"][sid]["distinct_peak_timestamps"],
                sid + ": distinct-peak count disagreement")
        if rr:
            require(generation_by_site[sid]["actual"] == len(rr) and
                    generation_by_site[sid]["unique_peak_timestamps"] == peaks,
                    sid + ": generation_scope mismatch")
        selected_indices = [int(r["window_index"]) for r in rr]
        affected_set = set(continuity_by_site[sid]["affected_indices"])
        selected_affected = sum(i in affected_set for i in selected_indices)
        selected_span = max((continuity_by_site[sid]["span_hours_by_window"][i]
                             for i in selected_indices), default=None)
        ct = continuity_records[sid]
        require(len(rr) == ct["selected_explanation_windows"] and
                selected_affected == ct["selected_explanation_windows_crossing_non_15_minute_interval"] and
                same(selected_span, ct["maximum_selected_explanation_window_span_hours"]),
                sid + ": actual explanation-window continuity differs from the recorded audit")
        selected_continuity[sid] = (selected_affected, selected_span)
        generated[sid], peak_counts[sid] = len(rr), peaks
    actual_total = sum(generated.values())
    require(actual_total == validation["explanation_records"], "Total generation count disagreement")
    total_peaks = sum(peak_counts.values())
    require(total_peaks == validation["explanation_distinct_peak_times"],
            "Global distinct-peak count disagreement")

    ab = load(run / "results/explanations/ablation_14211010.json")
    ab_counts = {k: len(v) for k, v in ab.items()}
    ab_peak_counts = {k: len({r["timestamp"] for r in v}) for k, v in ab.items()}
    require(len(ab_counts) == 4 and ab_counts == validation["ablation_records_per_condition"],
            "Ablation count mismatch")
    for r in tables[5]:
        require(int(r["n"]) == ab_counts[r["Configuration"]], "Table5 actual n differs")
    llm = load(run / "results/explanations/llm_comparison_14211010.json")
    require(set(llm) == {"llama3:8b", "mistral:7b"}, "Expected both original LLM backends")
    a, b = llm["llama3:8b"], llm["mistral:7b"]
    context_fields = ("station_id", "rank", "window_index", "timestamp")
    require(len(a) == len(b) == int(comparison["actual_per_model"]) and len(a) > 0,
            "Paired comparison size differs")
    require(all(tuple(x[k] for k in context_fields) == tuple(y[k] for k in context_fields)
                for x, y in zip(a, b)), "Paired models did not receive the same real windows")
    paired_n = len(a)
    require(validation["comparison_records_per_model"] == {k: len(v) for k, v in llm.items()},
            "Driver comparison counts differ")
    pair_rows = rows(run / "results/tables/table6_paired_differences.csv")
    require(len(pair_rows) == paired_n, "Paired differences CSV count differs")
    differences = [number(r["overall"]) for r in pair_rows]
    wtl = {"wins": sum(d > 0 for d in differences), "ties": sum(d == 0 for d in differences),
           "losses": sum(d < 0 for d in differences)}
    require(wtl == validation["comparison_wins_ties_losses"] and
            wtl == audit["comparison"]["wins_ties_losses"], "Wins/ties/losses disagree")
    require(sum(wtl.values()) == paired_n, "Invalid descriptive paired counts")

    supplement_path = run / "provenance/supplement_reproducibility_audit.json"
    supplement = load(supplement_path)
    require({f["id"] for f in supplement["findings"]} >= {"F1", "F2", "F3", "F4", "F5"},
            "Supplement audit findings are absent")
    supp_source = supplement["sources"]["official_supplement"]
    require(sha(supp_source["path"]) == supp_source["sha256"], "Official supplement hash changed")
    station_mapping_path = run / "provenance/station_metadata_03353200.json"
    station_mapping = load(station_mapping_path)
    require(station_mapping["official_name"] == "EAGLE CREEK AT ZIONSVILLE, IN" and
            same(station_mapping["lat"], 39.94642217) and same(station_mapping["lon"], -86.260249),
            "Actual Eagle Creek identity evidence changed")
    baseline = inside(args.baseline_root, ROOT)
    cpu_summary_path = baseline / "results/reproduction_summary.json"
    cpu = load(cpu_summary_path)
    require(cpu["source_commit_sha"] == COMMIT and cpu["validation"]["all_four_model_metrics_match_detection_json"],
            "The retained CPU baseline is not independently verified")
    freeze_files = sorted((baseline / "logs").glob("pip_freeze_*.txt"))
    cpu_versions = [(p, re.search(r"^torch==(.+)$", p.read_text(encoding="utf-8-sig"), re.M))
                    for p in freeze_files]
    cpu_versions = [(p, m.group(1).strip()) for p, m in cpu_versions if m]
    require(cpu_versions, "Retained baseline runtime freeze evidence is absent")
    cpu_freeze_path, cpu_torch = cpu_versions[-1]
    runner = file_required(ROOT / "run_full_reproduction.ps1")
    figures = audit["figures"]
    require(len(figures) == 9, "Nine actual result figures are not complete")
    figure_paths = []
    for fig in figures:
        p = inside(actual_path(fig["path"], run), run)
        require(p.suffix.lower() == ".png" and sha(p) == fig["sha256"] and
                p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"),
                "An actual PNG figure is missing, corrupted, or modified")
        figure_paths.append((fig, p))

    paper = ROOT / "source/WQ-RAG-master/paper_results"
    refs = {n: rows(paper / filename) for n, filename in TABLES.items()}
    reference_detection = {(r["station_id"], r["Model"]): r for r in refs[3]}
    reference_quality = {r["station_id"]: r for r in refs[4]}
    actual_quality = {r["station_id"]: r for r in tables[4]}
    llm_rows = {r["LLM"]: r for r in tables[6]}
    ref_llm_rows = {r["LLM"]: r for r in refs[6]}
    require(set(llm) <= set(llm_rows), "Table6 lacks actual model rows")
    out = run / "FINAL_REPRODUCTION_REPORT.md"
    entry_path = ROOT / "FINAL_RESULT.md"
    full_text = "\n".join([
        "# Reproduction summary", "",
        f"Verified {len(detection_rows)} detector rows and {actual_total} explanations.",
        f"Paired cases: {paired_n}.",
        "Station 03353200 is Eagle Creek. It differs from station 03351000 in the main article.",
        "Statistical labels and automatic scores do not establish causation.",
        "", "[Measurement and model tables](results/tables/)", "",
    ])
    entry = f"[Verified results]({out.relative_to(ROOT).as_posix()})\n"
    atomic_text(out, full_text)
    atomic_text(entry_path, entry)
    print(json.dumps({"status": "written", "report": str(out), "entrypoint": str(entry_path),
                      "detector_rows": 16, "explanations": actual_total, "paired_n": paired_n,
                      "source_blobs_verified": source_count,
                      "artifact_hashes_verified": len(artifact_entries),
                      "author_commit": COMMIT}, ensure_ascii=False))


if __name__ == "__main__":
    main()
