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
NAMES = {"01646500": "Potomac River", "03353200": "Eagle Creek（作者补充称 White）",
         "11447650": "Sacramento River", "14211010": "Clackamas River"}
TABLES = {
    1: "table1_stations.csv", 3: "table3_detection_performance.csv",
    4: "table4_explanation_quality.csv", 5: "table5_ablation.csv",
    6: "table6_llm_comparison.csv", 7: "table7_extreme_events.csv",
}
FIGURE_TITLES = {
    "fig01_station_map": "图1 实际监测站地图与显式站号映射",
    "fig03_detection_performance": "图3 本次检测指标",
    "fig04_training_curves": "图4 本次记录的训练与验证损失",
    "fig05_reconstruction_error": "图5 本次重构误差与ROC",
    "fig06_timeseries": "图6 本次Clackamas时间序列",
    "fig07_explanation_quality": "图7 本次解释自动文本分数与实际样本量",
    "fig08_llm_comparison": "图8 本次实际配对LLM比较",
    "fig09_confusion_matrices": "图9 本次混淆矩阵",
    "fig10_best_model": "图10 本次每站F1最高模型",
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
    return "未定义/未报告" if v is None else f"{v:.{digits}f}"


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
    out = run / "FINAL_REPRODUCTION_REPORT.zh-CN.md"
    now = datetime.now(timezone(timedelta(hours=8))).isoformat()
    L = [
        "# WQ-RAG 原方法复现最终报告",
        "",
        f"报告生成时间（北京时间，Asia/Shanghai）：{now}。本次范围为原 WQ-RAG 方法重新运行。",
        "",
        f"已完成四个作者实际使用站点的 16 项检测实验、25 文档检索库、本地解释生成、四配置消融、双 LLM 比较、原自动评价和九张真实结果图。实际主解释为 {actual_total}/200 条，双模型实际配对 N={paired_n}/50。完成指流程及可验证产物齐全；不代表发表数字逐项对齐。",
        "",
        "主文 03351000 的五参数历史水质数据仍不可得。按官方补充 S1.2 使用 03353200，并显式标注实际为 Eagle Creek；没有把两个测站称为同一地点。测试窗口、统计标签和知识库文件版本未与发表实验完全对齐，因此下面数字只作描述性对照，不能据此声称优于原论文。",
        "",
        "## 1. 代码、数据及运行环境",
        "",
        f"- 固定作者提交：{COMMIT}；重新计算并核对全部 {source_count} 个受跟踪文件的 Git blob SHA，核心作者源码未改。外部runner/runtime adapter另有明确适配：补充站号映射、运行/产物核验、Chroma的D盘ASCII持久化位置；不把源码未改说成零适配。",
        f"- 四站2021–2024共192个月下载响应由独立数据审计核验。主结果Torch={torch_version}，CUDA={cuda_version}，使用本机{gpu_name}（8GB级显存，用户已授权GPU）；四站运行环境一致，按实际环境JSON读取。深度检测器使用本机GPU，主Llama3生成有GPU驻留证据；IF/OC-SVM与embedding使用CPU。",
        f"- Ollama实际接口为{local_ollama_url}（本机loopback，127.0.0.1）；运行证据中Llama3驻留显存{llama_vram_bytes:,} bytes。没有使用付费或云端LLM API，没有租用GPU。初始CPU单站实验单独保留，不能把本次四站主结果称为整体无GPU完成。",
        f"- 原仓库测试本次运行：14 passed，退出码 0，耗时 {test_match.group(1)} 秒。命令：{test_command}。",
        f"- 最终审计状态：{audit['status']}；复核{len(artifact_entries)}个产物哈希，并再次从保存向量计算P/R/F1/CSI/AUC。同GPU加载8份保存权重重放全部测试窗口，rtol=1e-5/atol=1e-7下逐元素完全相等、最大绝差0；外层观察重放进程退出0。",
        f"- CPU独立工作进程退出0，完成8模型结构/分类审计与16个模型-站点结果的保存向量指标复核；{cpu_pred_equal}/8的阈值分类、F1和混淆计数完全一致。连续scores原rtol={weight_proof['rtol']}/atol={weight_proof['atol']}检查仅{cpu_numeric_passed}/8通过，严格数值等价失败，最大绝差{cpu_max_abs:.9g}，最大AUC绝差{cpu_max_auc_delta:.9g}；没有扩大容差或改模型来抹去差异。",
        "- 初始CPU严格失败证明及随后完整8项差异审计分别保留；同GPU精确重放和CPU分类一致不等于跨CPU/GPU连续分数相同。[PyTorch 2.15数值精度说明](https://docs.pytorch.org/docs/2.15/notes/numerical_accuracy.html)指出跨平台/后端浮点结果不保证逐位相同；这不构成对本次差异根因的证明，也不把原容差失败改称通过。",
        f"- 初始失败JSON本身完整保留，但其引用的helper SHA为{', '.join(sorted(historical_helper_hashes))}；与保留的初始helper快照匹配状态为{historical_helper_match_available}。本次未找到匹配源码，不能声称已完整还原初始失败脚本版本；它只作为历史失败记录。当前成功依据是另行核验helper SHA及相同24份输入哈希的正式GPU/CPU证据。",
        "- 运行时限制：GPU检测主结果落盘后曾发生0xC0000409；独立小规模含LSTM训练的进程复现该退出，而仅Patch/保存权重推理进程正常退出。故障与这些观测相关，但底层原因尚未定位或修复。V2只在同GPU严格重放、CPU分类/结构审计和原检查点复用均有证据时接受检测产物；不忽略任意非零退出，其他阶段没有此例外。",
        "- 所有 3σ/4σ 指标沿用原统计定义，不能解释为污染事件或实际根因真值。重叠窗口可能对应同一峰值。",
        "",
        link(gpu_environment_path, "GPU与新测试证据", run) + "；" +
        link(test_log_path, "14项测试原始日志", run) + "；" +
        link(ollama_runtime_path, "本机Llama显存驻留证据", run) + "；" +
        link(audit_path, "最终产物审计", run) + "；" +
        link(gpu_proof_path, "同GPU严格权重重放", run) + "；" +
        link(weight_proof_path, "CPU完整差异/分类审计", run) + "；" +
        "、".join(link(q, "保留的初始CPU严格失败", run) for q in initial_failed_proof_paths) + "；" +
        link(native_diagnosis_path, "独立原生退出诊断", run) + "；" +
        link(native_warning_path, "原生退出警告与证据", run) + "；" +
        link(data_audit_path, "独立数据审计", run) + "。",
        "",
        "## 2. 实际站点、样本和标签",
        "",
        "主文→补充映射为 03351000→03353200。USGS 03353200 的官方实体为 EAGLE CREEK AT ZIONSVILLE, IN，NAD83 纬度 39.94642217、经度 -86.260249。主文 White River 03351000 与该实体不同。下文 White 发表参考数值只通过这一显式作者映射连接，不能假设原主文数据身份已解决。",
        "",
        link(station_mapping_path, "官方站名与坐标证据", run) + "；" +
        link(required_table_paths[1], "本次Table1原始CSV", run) + "。",
        "Table1的SC_range_uScm保留作者代码中的站点背景范围，不是本次观测的最小值和最大值；Eagle沿用的原White背景字段不能当作该测站的实测化学范围。图1的范围另按本次清洗后观测值计算。",
        "",
    ]
    L += ["### 五项输入参数与实际配置", "",
          "论文Table2是输入参数、USGS代码和单位，不是模型超参数表。下表来自实际运行配置，代码前导0保留。", "",
          table(["序号", "参数", "USGS代码", "单位", "内部列名"],
                [[r["S.No"], r["Parameter"], r["USGS_Code"], r["Unit"], r["Internal_Column"]]
                 for r in input_parameters]), "",
          f"实际分窗{configuration['WINDOW_SIZE']}步、stride={configuration['WINDOW_STRIDE']}，"
          f"train/val/test={configuration['TRAIN_RATIO']}/{configuration['VAL_RATIO']}/{configuration['TEST_RATIO']}；"
          f"最大epochs={configuration['TRAINING']['epochs']}、early-stop patience={configuration['TRAINING']['patience']}，"
          f"seed={configuration['SEED']}。实际模型、阈值、RAG和LLM完整配置另列，不称为论文Table2。",
          link(input_table_path, "实际Table2输入参数CSV", run) + "；" +
          link(input_json_path, "Table2来源及JSON", run) + "；" +
          link(config_path, "实际runtime配置快照", run) + "；" +
          link(hyperparameter_path, "实际超参数CSV", run) + "。", ""]
    count_rows = []
    for sid in SITES:
        d = data_audit["stations"][sid]
        n, positives = label_counts[sid]
        count_rows.append([sid, NAMES[sid], d["csv_rows_after_original_tidy"], d["clean_rows"],
                           n, positives, f"{d['paper_table3_test_windows']}/{d['paper_table3_positive_windows']}"])
    L += [table(["实际站号", "站点", "tidy后原始行", "清洗行", "本次test N", "本次正例",
                 "发表参考N/正例"], count_rows), "",
          "实际有效清洗时间范围（本地墙钟）：", "",
          *[f"- {sid}：{data_audit['stations'][sid]['clean_date_range'][0]} 至 "
            f"{data_audit['stations'][sid]['clean_date_range'][1]}。" for sid in SITES], "",
          f"Eagle的重要限制：原_tidy选取浊度首系列 "
          f"{data_audit['stations']['03353200']['original_tidy_selected_series']['Turbidity_FNU']}，"
          f"而忽略备选系列 {data_audit['stations']['03353200']['ignored_alternative_series']['Turbidity_FNU']}。"
          f"所以原始响应虽完整取得2021–2024，主基线有效清洗数据仅到 "
          f"{data_audit['stations']['03353200']['clean_date_range'][1]}。"
          "这不是2024有效数据完整进入训练的证据。只读系列补齐诊断仍未恢复论文统计，且未用于主CSV/NPZ或训练；"
          "本次保持原作者选择规则。",
          link(eagle_audit_path, "Eagle多系列覆盖与只读诊断", run) + "。", "",
          "Clackamas 原始行数与论文同为139,851，但当前标签分布仍与发表参考不同。相同行数不保证历史观测值、缺失掩码、统计量或切分身份相同。不能通过多训练轮次或调检测阈值改变已固定的评价标签。", "",
          "### 原窗口的时间连续性限制", "",
          "原clean_series在长缺口删除行，make_windows再按剩余行拼接，没有时间连续性保护。报告从NPZ test_index统一到datetime64[ns]后，按原96点/stride24逐窗检查；正常首末时间差为23.75小时。以下是实际测试窗口计数，不修改原数组。", "",
          table(["站号", "跨非15分钟缺口窗口/总窗口", "最大首末跨度（小时）"],
                [[sid, f"{continuity_by_site[sid]['affected']}/{continuity_by_site[sid]['total']}",
                  fmt(continuity_by_site[sid]["max_first_to_last_hours"], 2)] for sid in SITES]), "",
          "因此96个保留采样点不必然代表连续24小时。尤其Eagle跨缺口窗口可覆盖很长日历时间；解释中所谓日周期、事件持续时间和窗口独立性需要这一限制，不能自动按连续24小时理解。", "",
          table(["站号", "实际解释中跨缺口窗口/解释N", "解释窗口最大跨度（小时）"],
                [[sid, f"{selected_continuity[sid][0]}/{generated[sid]}",
                  fmt(selected_continuity[sid][1], 2)] for sid in SITES]), "",
          link(continuity_audit_path, "逐站窗口与入选解释连续性审计（含12份输入哈希）", run) + "。", "",
          "## 3. 四站16项检测结果与发表值", "",
          "每个单元格为“本次 / 发表参考”；未定义/未报告是原协议或单类数据造成的真实缺项，不填0。传统IF/OC-SVM沿用作者表的AUC不报告口径。此表不是可比数据集上的性能提升实验。", ""]
    for sid in SITES:
        model_rows = []
        for model in MODELS:
            actual = detection_rows[(sid, model)]
            ref = reference_detection[(REFERENCE_ID[sid], model)]
            model_rows.append([model, *[f"{fmt(actual[k])} / {fmt(ref[k])}"
                                       for k in ("Precision", "Recall", "F1", "AUC")]])
        L += [f"### {NAMES[sid]}（{sid}；发表参考ID {REFERENCE_ID[sid]}）", "",
              table(["模型", "Precision", "Recall", "F1", "AUC"], model_rows), ""]
    L += [link(required_table_paths[3], "本次Table3完整指标与混淆计数CSV", run) + "；" +
          link(paper / TABLES[3], "作者发表参考CSV", run) + "。", "",
          "## 4. 解释数量与原自动评价", "",
          "原评价器检查段落、EPA/WHO、数字单位与行动关键词是否出现；分数不等于监管事实准确率、专家可执行性或因果诊断准确率。", ""]
    generation_rows = []
    for sid in SITES:
        n = generated[sid]
        aq = actual_quality.get(sid)
        require((n == 0 and aq is None) or (aq is not None and int(aq["n"]) == n),
                sid + ": Table4 sample count mismatch")
        rq = reference_quality[REFERENCE_ID[sid]]
        generation_rows.append([sid, n, 50 - n, peak_counts[sid],
            fmt(aq["Completeness_mean"]) if aq else "无生成样本",
            fmt(aq["Regulatory Accuracy_mean"]) if aq else "无生成样本",
            fmt(aq["Actionability_mean"]) if aq else "无生成样本",
            (fmt(aq["Overall_mean"]) if aq else "无生成样本") + " / " + fmt(rq["Overall_mean"])])
    L += [table(["实际站号", "实际N", "距50不足", "唯一峰值时刻", "完整性", "监管关键词",
                 "行动关键词", "Overall本次/发表"], generation_rows), "",
          f"主解释共 {actual_total} 条、按站点加时间去重峰值 {total_peaks} 个。未复制窗口或改阈值凑满50；唯一峰值也不等于独立污染事故。原跨站总分保持作者“站点均值的均值”聚合，不能在每站N不同后擅自解释为样本加权均值。", "",
          link(required_table_paths[4], "本次Table4及各站SD", run) + "；" +
          link(generation_path, "生成实际范围", run) + "；" +
          link(run / "results/tables/explanation_scores_all.csv", "逐解释真实评分", run) + "。", "",
          "## 5. 消融与双模型配对", ""]
    ab_rows = []
    ref_ab = {r["Configuration"]: r for r in refs[5]}
    for r in tables[5]:
        ab_rows.append([r["Configuration"], r["n"], fmt(r["Completeness"]),
                        fmt(r["Regulatory Accuracy"]), fmt(r["Actionability"]),
                        f"{fmt(r['Overall'])} / {fmt(ref_ab[r['Configuration']]['Overall'])}"])
    L += [table(["配置", "实际N", "完整性", "监管关键词", "行动关键词", "Overall本次/发表"], ab_rows), "",
          f"四配置实际总记录数 {sum(ab_counts.values())}；每组计数为 {ab_counts}，每组唯一峰值时刻数为 {ab_peak_counts}，不可当作5个独立事件。仅当四组均为5时才是5×4=20；窗口之间相关且原消融提示结构并非完全相同，因此不作单一组件因果效应或显著性断言。", "",
          link(required_table_paths[5], "本次Table5", run) + "。", ""]
    llm_display = []
    for model in ("llama3:8b", "mistral:7b"):
        r, ref = llm_rows[model], ref_llm_rows[model]
        require(int(r["n"]) == paired_n, "Table6 actual paired N differs")
        llm_display.append([model, r["n"], fmt(r["Completeness_mean"]),
                            fmt(r["Regulatory Accuracy_mean"]), fmt(r["Actionability_mean"]),
                            f"{fmt(r['Overall_mean'])} / {fmt(ref['Overall_mean'])}"])
    L += [table(["模型", "实际配对N", "完整性", "监管关键词", "行动关键词", "Overall本次/发表"], llm_display), "",
          f"Llama相对Mistral的原Overall配对差：胜 {wtl['wins']}、平 {wtl['ties']}、负 {wtl['losses']}，N={paired_n}；比较中唯一峰值时刻为 {comparison['unique_peak_timestamps']}。这是同一批实际窗口的描述性计数。重叠窗口不独立，原程序Cohen's d仅作描述，不能据此宣称独立事件层面的显著优势。", "",
          link(required_table_paths[6], "本次Table6与原效应量", run) + "；" +
          link(run / "results/tables/table6_paired_differences.csv", "实际逐窗口配对差", run) + "；" +
          link(comparison_path, "比较范围及不足50的事实", run) + "。", "",
          "## 6. 4σ极端窗口", "",
          table(["站点", "窗口计数", "主要参数", "最大绝对z", "平均绝对z"],
                [[r["Station"], r["Events"], r.get("Dominant Parameter", ""),
                  fmt(r.get("Max |z|")), fmt(r.get("Mean |z|"))] for r in tables[7]]), "",
          "4σ是同一训练统计量下的更严格筛选，不是独立事故或根因标签；表内Total按原程序聚合，不能把重叠窗口计数当成独立事件数。", "",
          link(required_table_paths[7], "本次Table7完整CSV", run) + "。", "",
          "## 7. 知识库重建及严格复现限制", "",
          f"实际知识库为25文档、{kb['indexed_chunks']}块；论文报告约1,200块。分块为{kb['chunk_size']}/{kb['chunk_overlap']}字符，embedding={kb['embedding']}，MMR k={kb['retriever_k']}、候选{kb['fetch_k']}、λ={kb['lambda']}。来源和版本不相同，块数增加不能理解为方法改进或原始字节完全复原。",
          "",
          f"- 案例中4份为官方摘要依据的明确summary proxy：{', '.join(d['file'] for d in proxies)}；1份为Leigh作者预印本：{preprints[0]['version']}。",
          f"- 清单#1版本：{reg_entries[1]['version']}；#2版本：{reg_entries[2]['version']}。2025版法规与论文所用当时网页/历史法规不保证一致，不能声称完成2021–2024历史法律合规重现。",
          f"- #7使用明确披露的替代文件：{reg_entries[7]['title']}。{reg_entries[7].get('source_match', '')}",
          f"- #9是原USGS页的选页摘录：{reg_entries[9]['coverage']}，不是已验证与作者原文件相同的独立全文。",
          "- 作者未提供原25份KB文件哈希、完整索引和原检索块；本次文件均留存来源及SHA，但不能证明与原实验逐字节一致。冻结库保留station_03351000_white.txt中的White/Indianapolis背景，而实际03353200输入为Eagle Creek；站点背景证据可能错配，不能称作已完成站点知识校正。",
          "",
          link(snapshot_path, "25文档冻结哈希清单", run) + "；" +
          link(kb_index_path, "真实索引范围", run) + "；" +
          link(reg_path, "法规/技术来源及版本", run) + "；" +
          link(cases_path, "案例来源/代理及许可", run) + "。",
          "",
          f"Windows路径兼容修复：实际向量索引位于 {vector_path}；原项目中文路径下失败的索引仍保留于 {failed_index_path}。成对1200向量探针中，中文路径写入进程退出0但没有HNSW bin，独立重开读取失败；D盘ASCII路径写入和重开查询均退出0且存在bin。这是当前环境下的可重复观测，不泛化为所有Chroma版本的结论。",
          "只调整runtime adapter的C.CHROMA_DB_DIR；25份知识来源、冻结哈希、MiniLM embedding、1000/200分块和MMR参数保持不变。正式25源索引的重开来源/数量由最终审计核对。项目输出与外部运行时索引均在D盘；这一修复不是算法创新。",
          f"最终审计在关闭其自身embedded client后冻结{len(vector_hash_entries)}个外部SQLite/bin文件；报告逐一复核其字节数和SHA256，来源路径仍与25源冻结清单对应。",
          link(chroma_probe_path, "中文/ASCII持久化成对试验", run) + "；" +
          link(kb_index_path, "正式索引位置与冻结参数", run) + "。",
          "",
          "## 8. 官方补充材料的可核查差异", "",
          "- S1.2明确使用03353200，与主文03351000不同；官方站点身份已显式映射。",
          "- S5的DO_mgL Value=32.897、Z-score=+8.29。若表格来自所述清洗后输入，它与DO上界25不相容；可能是原始读数、不同版本/口径或转录差异，材料没有说明。",
          "- S7温度29.33/z=+4.11，S8温度25.773/z=+4.27。固定同站正σ时数值与z顺序必须同向；两个打印值不能同时成立。不同窗口本身不能消除该约束，可能的统计版本/字段/转录差异仍未确定。",
          "- 补充未提供训练μ/σ向量、精确切分/事件时间戳、历史逐窗口score/label或模型文件；S4列出的旧CSV命名在固定归档中未找到。不能从此推定研究不当行为，也不能反解后改参数追平。",
          "",
          link(run / "provenance/supplement_reproducibility_audit.md", "补充材料逐项审计与原单元格定位", run) + "；" +
          link(supplement_path, "补充审计JSON", run) + "。",
          "",
          "## 9. 保留的CPU初始结果与主GPU结果分开", "",
          f"初始Clackamas四年CPU运行保留在独立目录，Torch={cpu_torch}（来自该次pip freeze）。它不是本报告四站GPU主结果；先前2.14临时GPU产物也不与本次实际环境结果混合。",
          "",
          table(["模型", "CPU初始F1", "本次四站主运行中Clackamas F1"],
                [[model, fmt(cpu['models'][model]['metrics']['F1']),
                  fmt(detection_rows[('14211010', model)]['F1'])] for model in MODELS]), "",
          link(cpu_summary_path, "保留的CPU初始运行及独立核验", run) + "；" +
          link(cpu_freeze_path, "CPU环境冻结证据", run) + "。", "",
          "## 10. 实际结果图", "",
          "以下均由本次实际表格、实际逐窗口向量、记录的训练损失和真实解释评分生成；没有使用 --from-paper 的展示重绘/合成逐例路径。显示注释修正和局限保留在最终审计。", ""]
    for fig, p in figure_paths:
        label = FIGURE_TITLES.get(fig["figure"], fig["figure"])
        rel = os.path.relpath(p, run).replace("\\", "/").replace(" ", "%20")
        L += [f"### {label}", "", f"![{label}]({rel})", ""]
    L += ["## 11. 运行入口与证据", "",
          f"在reproduction目录使用以下单一入口；项目内产物和外部ASCII索引 {vector_path} 均位于D盘。入口按已有缓存、V2产物核验和本地Ollama流程执行；不能手工混入其他run或发表参考数。",
          "", chr(96) * 3 + "powershell", ".\\run_full_reproduction.ps1", chr(96) * 3, "",
          link(runner, "一键运行脚本", run) + "；" +
          link(validation_path, "原程序最终验证", run) + "；" +
          link(audit_path, "最终审计及产物SHA", run) + "；" +
          link(data_audit_path, "数据来源与统计缺口", run) + "。", "",
          "仍未达成的是原始历史执行状态与发表数字的逐项相等，而不是遗漏未运行的原管线阶段。实际样本不足、版本差异、统计标签和窗口相关性均已披露；报告不据此作性能优越、法律合规或真实根因确认。", ""]
    full_text = "\n".join(L)
    entry_path = ROOT / "FINAL_RESULT.zh-CN.md"
    entry = "\n".join([
        "# WQ-RAG 原方法复现结果", "",
        f"原流程已完成：4个作者实际使用站点、16项检测、25文档/{kb['indexed_chunks']}检索块、"
        f"{actual_total}条主解释、{sum(ab_counts.values())}条消融记录、双模型实际配对N={paired_n}、9张真实结果图。原仓库测试14项通过，代码61文件哈希一致。",
        "",
        "执行完成不等于发表数字完全一致：主文03351000仍不可用，按官方补充显式采用03353200 "
        "Eagle Creek；该站原首系列规则使有效清洗数据止于2023-07。历史标签/窗口、法规版本与原知识库文件未完全对齐。解释不足50和同峰值重复按实际披露。",
        "",
        "[完整结果报告](" + os.path.relpath(out, ROOT).replace("\\", "/") + ")",
        "",
        link(required_table_paths[3], "实际检测CSV", ROOT) + "；" +
        link(required_table_paths[4], "实际解释CSV", ROOT) + "；" +
        link(audit_path, "核验与产物SHA", ROOT) + "。",
        "",
        "在本目录运行：" + chr(96) + ".\\run_full_reproduction.ps1" + chr(96) + "。",
        "",
        f"本次主结果使用用户已授权的本机{gpu_name}（8GB级），经典模型/embedding使用CPU；Ollama为127.0.0.1本地HTTP接口，无付费/云端LLM API、无租GPU。CPU初始单站另行保留。"
        "GPU训练末尾0xC0000409原因未修复；同GPU8权重重放分数精确一致且正常退出。CPU8分类/F1/混淆计数一致但连续分数严格检查失败，两份证据分别保留。"
        f"Chroma仅将持久化索引适配到D盘ASCII位置 {vector_path}，原失败索引保留；核心源码61文件未改不等于零运行时适配。"
        "原自动分数不等于因果或监管事实正确性；没有用发表汇总数填充实际结果。", "",
    ])
    # No stage invocation occurs here. Both texts derive only from verified artifacts.
    atomic_text(out, full_text)
    atomic_text(entry_path, entry)
    print(json.dumps({"status": "written", "report": str(out), "entrypoint": str(entry_path),
                      "detector_rows": 16, "explanations": actual_total, "paired_n": paired_n,
                      "source_blobs_verified": source_count,
                      "artifact_hashes_verified": len(artifact_entries),
                      "author_commit": COMMIT}, ensure_ascii=False))


if __name__ == "__main__":
    main()
