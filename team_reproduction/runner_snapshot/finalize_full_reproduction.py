"""Audit and plot completed local WQ-RAG results using original computations.

Run only after full_reproduction.py evaluate has finished. No training, generation,
network retrieval, paper-number mode, or synthetic per-anomaly records are used.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def digest(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def json_safe(value):
    if isinstance(value, dict): return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value): return None
    if isinstance(value, Path): return str(value)
    if hasattr(value, "item"): return json_safe(value.item())
    return value


def inspect_weight_proofs(run, expected_sites):
    """Read actual proof receipts and hashes only; perform no forward pass."""
    manifest = json.loads((ROOT / "source_tree_manifest.json").read_text(encoding="utf-8-sig"))
    expected_models = {(s, m) for s in expected_sites for m in ("PatchTST", "LSTM-AE")}
    expected_metrics = {(s, m) for s in expected_sites for m in ("PatchTST", "LSTM-AE", "IF", "OC-SVM")}
    required = {str(p.relative_to(run)) for s in expected_sites for p in (
        run / f"data/raw/station_{s}.csv", run / f"data/processed/station_{s}.npz", run / f"results/scores_{s}.npz",
        run / f"results/detection_{s}.json", run / f"results/models/PatchTST_{s}.pt", run / f"results/models/LSTM-AE_{s}.pt")}

    def hashes(proof):
        declared = proof.get("artifact_hashes", []); checks = []
        for entry in declared:
            p = (run / entry["path"]).resolve()
            valid = p.is_relative_to(run) and p.is_file() and p.stat().st_size == entry["bytes"] and digest(p) == entry["sha256"]
            checks.append({"path": entry["path"], "matched": valid})
        names = {x["path"] for x in declared}
        return checks, bool(checks) and len(names) == len(declared) == 24 and required == names and all(x["matched"] for x in checks)

    def identity(proof):
        return (Path(proof.get("run_root", "")).resolve() == run and proof.get("source_files_verified") == 61 and
                proof.get("source_commit", proof.get("source_commit_sha")) == manifest["commit_sha"] and
                proof.get("source_manifest_sha256") == digest(ROOT / "source_tree_manifest.json"))

    cpu_path = run / "provenance/cpu_weight_forward_verification.json"
    gpu_path = run / "provenance/gpu_weight_forward_verification.json"
    cpu = json.loads(cpu_path.read_text(encoding="utf-8-sig")); gpu = json.loads(gpu_path.read_text(encoding="utf-8-sig"))
    cr, gr = cpu.get("model_records", []), gpu.get("model_records", [])
    ch, cpu_hashes_ok = hashes(cpu); gh, gpu_hashes_ok = hashes(gpu)
    cpu_inputs = {str(Path(x["path"])): (x["bytes"], x["sha256"]) for x in cpu.get("artifact_hashes", [])}
    gpu_inputs = {str(Path(x["path"])): (x["bytes"], x["sha256"]) for x in gpu.get("artifact_hashes", [])}
    same_24_inputs = len(cpu_inputs) == len(gpu_inputs) == 24 and cpu_inputs == gpu_inputs
    classification_metrics = ("Precision", "Recall", "F1", "CSI", "TP", "FP", "FN", "TN", "Accuracy")
    exact_cpu_classification = all(r.get("cpu_predictions_with_saved_threshold_equal") is True and
        r.get("cpu_prediction_disagreements") == 0 and all(r["cpu_metrics_with_saved_threshold"].get(k) == r["stored_gpu_metrics"].get(k)
        for k in classification_metrics) for r in cr)
    cpu_ok = (identity(cpu) and cpu.get("status") in ("passed", "completed_with_numerical_differences") and
        cpu.get("exit_code") == 0 and cpu.get("observed_worker_exit_code") == 0 and cpu.get("device") == "cpu" and
        cpu.get("cuda_version") is None and str(cpu.get("torch", "")).startswith("2.15.") and
        cpu.get("sanity_checks_passed") is True and cpu.get("models_tested") == 8 and cpu.get("metrics_verified") == 16 and
        cpu.get("classification_exact_models") == 8 and cpu.get("classification_disagreement_windows") == 0 and
        cpu.get("rtol") == 1e-4 and cpu.get("atol") == 1e-6 and
        cpu.get("helper_sha256") == digest(ROOT / "verify_detector_artifacts.py") and
        len(cr) == 8 and {(r["station_id"], r["model"]) for r in cr} == expected_models and
        all(r.get("weights_only") is True and r.get("map_location") == "cpu" for r in cr) and exact_cpu_classification and
        len(cpu.get("metrics", [])) == 16 and {(r["station_id"], r["model"]) for r in cpu["metrics"]} == expected_metrics and
        all(r.get("passed") is True for r in cpu["metrics"]) and cpu_hashes_ok and same_24_inputs)
    controller = Path(gpu.get("controller_script", "")).resolve(); worker = Path(gpu.get("worker_script", "")).resolve()
    gpu_script_identity = (controller == ROOT / "verify_gpu_detector_artifacts.py" and controller.is_file() and
        digest(controller) == gpu.get("controller_script_sha256") and worker.is_relative_to(run / "provenance") and
        worker.is_file() and digest(worker) == gpu.get("worker_script_sha256"))
    gpu_ok = (identity(gpu) and gpu.get("status") == "verified" and gpu.get("device") == "cuda" and
        gpu.get("parent_observed_exit_code") == 0 and gpu.get("observed_worker_exit_code") == 0 and
        gpu.get("all_models_process", {}).get("parent_observed_exit_code") == 0 and
        gpu.get("models_tested") == 8 and gpu.get("models_verified") == 8 and
        gpu.get("all_input_hashes_unchanged") is True and gpu.get("classification_disagreement_windows") == 0 and
        len(gr) == 8 and {(r["station_id"], r["model"]) for r in gr} == expected_models and
        all(r.get("allclose") is True and r.get("rtol") == 1e-5 and r.get("atol") == 1e-7 and
            r.get("prediction_class_difference_count") == 0 and r.get("saved_scores_match_saved_predictions") is True and
            r.get("test_labels_match_processed") is True and r.get("finite_forward_scores") is True and
            r.get("weights_only") is True and r.get("map_location") == "cuda" for r in gr) and gpu_hashes_ok and gpu_script_identity and same_24_inputs)
    history = []
    for p in sorted((run / "provenance").glob("cpu_weight_forward_verification.initial_strict_failed_*.json")):
        old = json.loads(p.read_text(encoding="utf-8-sig")); old_helper_hash = old.get("helper_sha256")
        matching_helpers = [s for s in (run / "provenance").glob("verify_detector_artifacts.initial_strict_*.py") if digest(s) == old_helper_hash]
        preserved = (old.get("status") == "failed" and old.get("rtol") == 1e-4 and old.get("atol") == 1e-6 and
            p.stem.endswith(digest(p)[:12]) and any(r.get("allclose") is False for r in old.get("model_records", [])))
        history.append({"path": str(p), "sha256": digest(p), "status": old.get("status"), "preserved": preserved,
                        "referenced_helper_sha256": old_helper_hash, "matching_helper_snapshot_available": bool(matching_helpers),
                        "helper_snapshot_limitation": None if matching_helpers else "Matching initial-failure helper source was not found; this receipt preserves failure history only and is not current success evidence.",
                        "helper_snapshots": [{"path": str(s), "sha256": digest(s)} for s in matching_helpers]})
    history_ok = bool(history) and all(h["preserved"] for h in history)
    continuous_cpu_ok = bool(cpu_ok and cpu.get("strict_numeric_tolerance_passed") is True and all(r.get("allclose") is True for r in cr))
    cpu_info = {"path": str(cpu_path), "sha256": digest(cpu_path), "status": cpu.get("status"), "gate_passed": cpu_ok,
        "observed_worker_exit_code": cpu.get("observed_worker_exit_code"), "models_tested": cpu.get("models_tested"),
        "models_verified": cpu.get("models_verified"), "metrics_verified": cpu.get("metrics_verified"),
        "classification_exact_models": cpu.get("classification_exact_models"), "rtol": cpu.get("rtol"), "atol": cpu.get("atol"),
        "continuous_numeric_agreement_verified": continuous_cpu_ok, "artifact_hash_checks": ch, "model_records": cr}
    gpu_info = {"path": str(gpu_path), "sha256": digest(gpu_path), "status": gpu.get("status"), "gate_passed": gpu_ok,
        "parent_observed_exit_code": gpu.get("parent_observed_exit_code"), "observed_worker_exit_code": gpu.get("observed_worker_exit_code"),
        "models_verified": gpu.get("models_verified"), "rtol": 1e-5, "atol": 1e-7,
        "all_gpu_score_arrays_bitwise_equal": gpu.get("all_gpu_score_arrays_bitwise_equal"), "artifact_hash_checks": gh, "model_records": gr}
    return {"cpu": cpu_info, "gpu": gpu_info, "history": history, "history_preserved": history_ok, "same_24_current_input_hashes": same_24_inputs,
            "weights_forward_verified": bool(cpu_ok and gpu_ok and history_ok),
            "gpu_weight_forward_verified": bool(gpu_ok), "cpu_decision_forward_verified": bool(cpu_ok),
            "cpu_continuous_score_agreement_verified": continuous_cpu_ok}


def inspect_retrieval_traces(run, expected_calls, expected_sources, k):
    """Audit actual observer records; observer does not identify model/rank/window."""
    trace_path = run / "provenance/retrieval_traces.jsonl"
    rows = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    counts = Counter(row.get("stage") for row in rows); fingerprints = {}; chunk_checks = []
    for row in rows:
        chunks = row.get("chunks", [])
        valid = len(chunks) == k and all(c.get("metadata", {}).get("source") in expected_sources and
            isinstance(c.get("text"), str) and bool(c["text"].strip()) for c in chunks)
        chunk_checks.append(valid)
        fingerprint = hashlib.sha256(json.dumps(chunks, ensure_ascii=False, sort_keys=True,
            separators=(",", ":")).encode("utf-8")).hexdigest()
        fingerprints.setdefault(row.get("query"), {"context_hashes": set(), "calls": 0, "stages": Counter()})
        group = fingerprints[row.get("query")]; group["context_hashes"].add(fingerprint)
        group["calls"] += 1; group["stages"][row.get("stage")] += 1
    events_path = run / "provenance/execution_events.jsonl"
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    retry_bounds = Counter()
    for event in events:
        if event.get("event") == "generation_transport_error": retry_bounds[event.get("stage")] += 1
        elif event.get("event") == "ablation_transport_error": retry_bounds["ablation"] += 2
    extras = {stage: counts[stage] - number for stage, number in expected_calls.items()}
    counts_ok = (not (set(counts) - set(expected_calls)) and
                 all(0 <= extras[stage] <= retry_bounds[stage] for stage in expected_calls))
    singleton = bool(fingerprints) and all(len(v["context_hashes"]) == 1 for v in fingerprints.values())
    return {"path": str(trace_path), "sha256": digest(trace_path), "calls": len(rows),
        "expected_calls": expected_calls, "actual_calls_by_stage": dict(counts), "extra_calls_by_stage": extras,
        "documented_transport_retry_upper_bounds": dict(retry_bounds), "call_counts_with_retry_evidence_valid": counts_ok,
        "all_calls_have_k_chunks_from_frozen_source_inventory": bool(rows) and all(chunk_checks),
        "same_query_context_fingerprint_singleton_across_all_stages": singleton,
        "unique_queries": len(fingerprints), "query_contexts": {q: {"context_hashes": sorted(v["context_hashes"]),
            "calls": v["calls"], "stages": dict(v["stages"])} for q, v in fingerprints.items()},
        "attribution_limit": "Observer stores query, stage and ordered chunks, but no model/rank/window ID. Per-occurrence model attribution is unavailable; query-level context invariance is verified.",
        "passed": counts_ok and singleton and bool(rows) and all(chunk_checks)}

def export_run_configuration(C, run, source_commit):
    """Export static actual runner inputs; paper Table 2 is not a hyperparameter table."""
    import csv
    C.TABLES_DIR.mkdir(parents=True, exist_ok=True)
    config_source = ROOT / "source/WQ-RAG-master/wqrag/config.py"
    rows = []
    for number, column in enumerate(C.PARAM_ORDER, 1):
        codes = [code for code, name in C.PARAMETERS.items() if name == column]
        if len(codes) != 1: raise RuntimeError(f"Parameter-code mapping is not unique: {column}")
        label, unit = C.PARAM_DISPLAY[column]
        rows.append({"S.No": number, "Parameter": label, "USGS_Code": codes[0], "Unit": unit or "—", "Internal_Column": column})
    target = C.TABLES_DIR / "table2_input_parameters.csv"
    with target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    table_json = C.TABLES_DIR / "table2_input_parameters.json"
    table_json.write_text(json.dumps({"title": "Input water quality parameters", "paper_reference": "Table 2, manuscript PDF page 4",
        "not_hyperparameter_table": True, "config_source": str(config_source), "config_source_sha256": digest(config_source),
        "source_commit": source_commit, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    actual = {k: json_safe(getattr(C, k)) for k in vars(C) if k.isupper() and not k.startswith("_")}
    snapshot = C.TABLES_DIR / "actual_run_config.json"
    snapshot.write_text(json.dumps({"snapshot_kind": "actual imported runner configuration", "source_commit": source_commit,
        "config_source_sha256": digest(config_source), "configuration": actual,
        "runtime_overrides_note": "Explicit author-supplement Eagle mapping and D-only ASCII Chroma path are runtime compatibility overrides; source config is unchanged.",
        "paper_results_read": False}, ensure_ascii=False, indent=2), encoding="utf-8")
    groups = ("PATCHTST", "LSTM_AE", "TRAINING", "ISOLATION_FOREST", "ONE_CLASS_SVM")
    hyper = [{"Group": group, "Parameter": key, "Value": json.dumps(json_safe(value), ensure_ascii=False)}
             for group in groups for key, value in getattr(C, group).items()]
    scalars = ("SEED", "OCSVM_MAX_TRAIN", "WINDOW_SIZE", "WINDOW_STRIDE", "SAMPLING_MINUTES", "MAX_GAP_STEPS",
        "TRAIN_RATIO", "VAL_RATIO", "TEST_RATIO", "LABEL_SIGMA", "EXTREME_EVENT_SIGMA", "THRESHOLD_ALPHAS",
        "THRESHOLD_PERCENTILES", "THRESHOLD_MIN_PRECISION", "FIXED_ALPHA", "EMBEDDING_MODEL", "CHUNK_SIZE",
        "CHUNK_OVERLAP", "RETRIEVER_K", "RETRIEVER_FETCH_K", "RETRIEVER_LAMBDA", "LLM_PRIMARY", "LLM_COMPARISON",
        "LLM_TEMPERATURE", "LLM_MAX_TOKENS", "N_EXPLANATIONS_PER_STATION", "N_LLM_COMPARISON", "N_ABLATION")
    hyper.extend({"Group": "PIPELINE", "Parameter": key, "Value": json.dumps(json_safe(getattr(C, key)), ensure_ascii=False)} for key in scalars)
    hyper_csv = C.TABLES_DIR / "actual_hyperparameters.csv"
    with hyper_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=("Group", "Parameter", "Value")); writer.writeheader(); writer.writerows(hyper)
    return [{"path": str(p.relative_to(run)), "bytes": p.stat().st_size, "sha256": digest(p), "role": role}
        for p, role in ((target, "paper Table 2 actual input parameters"), (table_json, "paper Table 2 provenance"),
                        (snapshot, "actual runtime configuration snapshot"), (hyper_csv, "actual hyperparameters; not paper Table 2"))]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, default=ROOT / "runs/full_reproduction_20261202")
    parser.add_argument("--eagle-metadata", type=Path, default=None)
    args = parser.parse_args()
    run = args.run_root.resolve()
    if run.drive.upper() != "D:" or not run.is_relative_to(ROOT):
        raise RuntimeError("The run and all outputs must remain under this D: reproduction directory")
    # Keep standalone use on D: too; no HOME or persistent system setting changes.
    sys.dont_write_bytecode = True
    for key, relative in {"TEMP": "tmp", "TMP": "tmp", "TMPDIR": "tmp",
                          "MPLCONFIGDIR": "cache/matplotlib", "XDG_CACHE_HOME": "cache/xdg",
                          "HF_HOME": "cache/huggingface", "TORCH_HOME": "cache/torch",
                          "CUDA_CACHE_PATH": "cache/cuda"}.items():
        directory = ROOT / relative
        directory.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(directory)
    os.environ["ANONYMIZED_TELEMETRY"] = "False"
    os.environ["WQRAG_ROOT"] = str(run)
    # This import MUST precede figures: it applies the explicitly documented
    # author-supplement 03353200 mapping before station-label dictionaries exist.
    import full_reproduction as driver
    C = driver.C
    from wqrag import figures as F, preprocessing as P, evaluation as E
    from wqrag.detection import detection_metrics, results_to_table3
    from wqrag.thresholding import select_threshold, fixed_threshold
    from wqrag.explainer import extract_anomalies
    import numpy as np
    import pandas as pd
    from pandas.testing import assert_frame_equal
    from matplotlib.text import Text

    audit = {"created_at_utc": datetime.now(timezone.utc).isoformat(), "run_root": str(run),
             "wrapper_sha256": digest(Path(__file__)), "driver_sha256": digest(ROOT / "full_reproduction.py"),
             "source_manifest_sha256": digest(ROOT / "source_tree_manifest.json"),
             "mode": "observed local results only", "checks": [], "shortfalls": [], "warnings": [],
             "weights_forward_verified": False,
             "figures": [], "stations": {}, "automatic_scores":
             "Original regex/pattern checks; not expert regulatory validation or causal accuracy",
             "reference_labels": "Original training-standardized +/-3 sigma statistical labels",
             "supplement_mapping": {"printed_main_text_id": "03351000", "actual_supplement_id": "03353200",
                                    "actual_name": "Eagle Creek at Zionsville, IN", "author_label": "White River"}}
    audit_path = run / "provenance/final_audit.json"

    def check(name, passed, **detail):
        audit["checks"].append({"name": name, "passed": bool(passed), **detail})
        return bool(passed)

    def write_audit():
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        temporary = audit_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(json_safe(audit), ensure_ascii=False, indent=2,
                                        allow_nan=False), encoding="utf-8")
        os.replace(temporary, audit_path)

    def load(path):
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))

    def close(a, b):
        if a is None or pd.isna(a): return b is None or bool(pd.isna(b))
        return b is not None and bool(np.isclose(float(a), float(b), rtol=1e-9, atol=1e-12, equal_nan=True))

    def same_context(actual, expected):
        if len(actual) != len(expected): return False
        fields = ("station_id", "rank", "window_index", "peak_step", "timestamp", "retrieval_query")
        numbers = ("reconstruction_error", "threshold", "severity_score")
        return all(all(r.get(k) == a[k] for k in fields) and
                   all(close(r.get(k), a[k]) for k in numbers) and
                   all(set(r.get(group, {})) == set(a[group]) and
                       all(close(r[group][k], a[group][k]) for k in a[group])
                       for group in ("parameters", "deviations")) for r, a in zip(actual, expected))

    def artifact_hashes():
        return [{"path": str(p.relative_to(run)), "bytes": p.stat().st_size, "sha256": digest(p)}
            for folder in (C.RAW_DATA_DIR, C.PROCESSED_DIR, C.RESULTS_DIR, run / "raw_responses") if Path(folder).exists()
            for p in sorted(Path(folder).rglob("*")) if p.is_file() and p.suffix.lower() in (".csv", ".json", ".npz", ".pt", ".png")]

    def table_check(name, expected, filename, keys=(), index=False):
        try:
            actual = pd.read_csv(C.TABLES_DIR / filename, dtype={"station_id": str, "USGS_ID": str}, index_col=0 if index else None,
                                 keep_default_na=filename != "table7_extreme_events.csv")
            left, right = expected.copy(), actual.copy()
            if keys:
                left = left.sort_values(list(keys)).reset_index(drop=True)
                right = right.sort_values(list(keys)).reset_index(drop=True)
            assert_frame_equal(left, right, check_dtype=False, check_exact=False, rtol=1e-9, atol=1e-12)
            check(name, True, rows=len(actual), file=filename)
        except Exception as error:
            check(name, False, file=filename, error=str(error))

    required = [C.RESULTS_DIR / "final_validation.json", run / "provenance/cpu_weight_forward_verification.json",
                run / "provenance/gpu_weight_forward_verification.json", run / "provenance/weight_verification_rule_v2.json",
                run / "provenance/native_shutdown_warning.json"] + [C.TABLES_DIR / x for x in
        ("table1_stations.csv", "table3_detection_performance.csv", "table4_explanation_quality.csv", "explanation_scores_all.csv",
         "table5_ablation.csv", "table6_llm_comparison.csv", "table6_paired_differences.csv",
         "table7_extreme_events.csv")]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        audit.update(status="not_ready", missing_required_outputs=missing)
        write_audit()
        print(json.dumps({"status": "not_ready", "audit": str(audit_path), "missing": missing}))
        return 2

    source_manifest = load(ROOT / "source_tree_manifest.json")
    source_checks = []
    for entry in source_manifest["entries"]:
        if entry["type"] != "blob": continue
        path = driver.SOURCE / entry["path"]
        data = path.read_bytes() if path.is_file() else b""
        git_sha = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        source_checks.append({"path": entry["path"], "expected_git_sha1": entry["sha"],
                              "actual_git_sha1": git_sha, "sha256": hashlib.sha256(data).hexdigest(),
                              "matched": path.is_file() and git_sha == entry["sha"]})
    audit["source_files"] = source_checks
    audit["source_commit"] = source_manifest["commit_sha"]
    check("61_original_source_files_unchanged", len(source_checks) == 61 and all(x["matched"] for x in source_checks),
          verified_count=sum(x["matched"] for x in source_checks), expected_count=61)

    try:
        gates = inspect_weight_proofs(run, list(driver.PAPER_SITES))
        audit["verification_rule_version"] = 2
        for key in ("weights_forward_verified", "gpu_weight_forward_verified", "cpu_decision_forward_verified", "cpu_continuous_score_agreement_verified"):
            audit[key] = gates[key]
        audit["cpu_weight_forward_verification"] = gates["cpu"]
        audit["gpu_weight_forward_verification"] = gates["gpu"]
        audit["initial_failed_cpu_evidence"] = gates["history"]
        audit["cpu_gpu_proofs_same_24_current_inputs"] = gates["same_24_current_input_hashes"]
        if any(not h["matching_helper_snapshot_available"] for h in gates["history"]):
            audit["warnings"].append({"kind": "initial_cpu_failure_helper_source_gap",
                "summary": "Initial failed CPU receipt is preserved, but its referenced helper source snapshot was not found. Current success uses separately verified live CPU/GPU helpers and identical 24 input hashes."})
        rule_path = run / "provenance/weight_verification_rule_v2.json"
        audit["verification_rule_provenance"] = {"path": str(rule_path), "sha256": digest(rule_path)}
        check("gpu_same_hardware_8_checkpoint_score_replay_clean_exit", gates["gpu_weight_forward_verified"])
        check("cpu_8_exact_decisions_classification_metrics_16_saved_metrics_clean_exit", gates["cpu_decision_forward_verified"])
        check("initial_strict_cpu_failure_preserved", gates["history_preserved"])
        check("combined_weight_validation_v2", gates["weights_forward_verified"])
        if not gates["cpu_continuous_score_agreement_verified"]:
            audit["warnings"].append({"kind": "cpu_gpu_continuous_score_numerical_difference",
                "summary": "Original CPU rtol=1e-4/atol=1e-6 comparison did not pass. Same-GPU score replay and CPU classification decisions are independently checked; CPU score tolerance is not loosened.",
                "evidence": gates["cpu"]["path"]})
    except Exception as error:
        check("checkpoint_weight_verification_v2", False, error=f"{type(error).__name__}: {error}")
    warning_path = run / "provenance/native_shutdown_warning.json"
    warning = load(warning_path)
    audit["native_shutdown_warning"] = {"path": str(warning_path), "sha256": digest(warning_path), **warning}
    audit["warnings"].append({"kind": "unresolved_native_trainer_shutdown", "hex_code": warning.get("hex_code"),
        "summary": "GPU trainer persisted its artifacts then exited abnormally. CPU artifact validation does not establish or fix the native cause.",
        "native_cause_resolved": warning.get("native_cause_resolved"), "evidence": str(warning_path)})
    check("initial_native_exit_warning_preserved_without_fix_claim",
          str(warning.get("hex_code", "")).upper() == "0XC0000409" and warning.get("native_cause_resolved") is False)

    audit["configuration_artifacts"] = export_run_configuration(C, run, source_manifest["commit_sha"])
    check("paper_table2_five_actual_input_parameters_and_static_config_exported", len(C.PARAM_ORDER) == 5)

    expected_sites = list(driver.PAPER_SITES)
    available = driver.sites()
    audit["available_station_ids"] = available
    audit["missing_station_ids"] = [sid for sid in expected_sites if sid not in available]
    for sid in audit["missing_station_ids"]: audit["shortfalls"].append(f"{sid}: raw station unavailable; N/A in figures")
    prepared, detections, scores, chosen, all_records, observed_sc = {}, {}, {}, {}, [], {}
    for sid in available:
        try:
            raw = P.load_raw_station(sid)
            fresh = P.prepare_station(sid)  # Original preprocessing; no cache writes.
            saved = P.StationData.load(C.PROCESSED_DIR / f"station_{sid}.npz")
            array_names = ("mean", "std", "train", "val", "test", "train_labels", "val_labels", "test_labels", "test_series")
            arrays_equal = all(np.array_equal(getattr(fresh, key), getattr(saved, key)) for key in array_names)
            arrays_equal &= np.array_equal(fresh.test_index.values.astype("datetime64[ns]"),
                                          saved.test_index.values.astype("datetime64[ns]")) and fresh.columns == saved.columns
            arrays_equal &= fresh.n_raw_rows == saved.n_raw_rows and fresh.n_clean_rows == saved.n_clean_rows
            check(f"{sid}:raw_to_processed_arrays", arrays_equal)
            check(f"{sid}:statistical_class_labels", all(np.array_equal(P.label_windows(getattr(saved, part)),
                  getattr(saved, part + "_labels")) for part in ("train", "val", "test")))
            det = load(C.RESULTS_DIR / f"detection_{sid}.json")
            with np.load(C.RESULTS_DIR / f"scores_{sid}.npz") as archive:
                store = {key: archive[key] for key in archive.files}
            check(f"{sid}:score_reference_labels", np.array_equal(store["labels"], saved.test_labels))
            check(f"{sid}:test_count", det["n_test"] == len(saved.test))
            for model in C.MODEL_ORDER:
                pred = store[f"{model}_pred"]
                check(f"{sid}:{model}:prediction_shape_and_classes", pred.shape == saved.test_labels.shape and
                      set(np.unique(pred)).issubset({0, 1}))
                continuous = store.get(f"{model}_test") if model in ("PatchTST", "LSTM-AE") else None
                metrics = detection_metrics(saved.test_labels, pred, continuous)
                check(f"{sid}:{model}:metrics_and_confusion", all(close(value, det["models"][model].get(key))
                      for key, value in metrics.items()), recomputed=metrics)
                if continuous is not None:
                    md = det["models"][model]
                    check(f"{sid}:{model}:scores_and_predictions", len(continuous) == len(pred) and
                          np.isfinite(continuous).all() and np.array_equal(pred, (continuous > md["threshold"]).astype(int)))
                    selected = select_threshold(store[f"{model}_train"], store[f"{model}_val"], saved.val_labels)
                    check(f"{sid}:{model}:original_validation_threshold", close(selected.threshold, md["threshold"]) and
                          selected.rule == md["threshold_rule"] and close(fixed_threshold(store[f"{model}_train"]), md["fixed_threshold"]))
                    check(f"{sid}:{model}:training_history", 0 < len(md["train_loss"]) <= C.TRAINING["epochs"] and
                          len(md["train_loss"]) == len(md["val_loss"]) and np.isfinite(md["train_loss"]).all() and
                          np.isfinite(md["val_loss"]).all() and 1 <= md["best_epoch"] <= len(md["train_loss"]))
                    check(f"{sid}:{model}:saved_weights", (C.MODELS_DIR / f"{model}_{sid}.pt").is_file())
            aa = extract_anomalies(saved, store["PatchTST_test"], det["models"]["PatchTST"]["threshold"], top_n=50)
            rr = load(C.EXPLANATIONS_DIR / f"explanations_{sid}.json")
            selected_keys = [(a["rank"], a["window_index"]) for a in aa]
            actual_keys = [(a["rank"], a["window_index"]) for a in rr]
            valid = all(driver.good(r) and not r["explanation"].lstrip().lower().startswith("error") for r in rr)
            context_equal = actual_keys == selected_keys and same_context(rr, aa)
            check(f"{sid}:generation_real_flagged_windows_no_padding", context_equal and len(rr) <= 50 and
                  len(set(actual_keys)) == len(rr) and valid and all(r.get("llm_model") == C.LLM_PRIMARY for r in rr))
            flagged = int((store["PatchTST_test"] > det["models"]["PatchTST"]["threshold"]).sum())
            audit["stations"][sid] = {"raw_rows": len(raw), "raw_first_timestamp": str(raw.index.min()),
                "raw_last_timestamp": str(raw.index.max()), "clean_rows": saved.n_clean_rows,
                "train_N": len(saved.train), "val_N": len(saved.val), "test_N": len(saved.test),
                "test_positive_N": int(saved.test_labels.sum()), "test_negative_N": int((saved.test_labels == 0).sum()),
                "raw_index_timezone": str(raw.index.tz), "processed_index_timezone": str(saved.test_index.tz),
                "timestamp_check": "UTC/nanosecond values compared using the original NPZ serialization representation",
                "flagged_windows": flagged, "requested_explanations": 50, "actual_explanations": len(rr),
                "distinct_peak_timestamps": len({r["timestamp"] for r in rr}), "all_records_non_error": valid,
                "continuous_scores_recomputed_from_weights_by_gpu": audit.get("gpu_weight_forward_verified", False),
                "continuous_scores_recomputed_from_weights_by_cpu": audit.get("cpu_continuous_score_agreement_verified", False),
                "cpu_predictions_and_classification_metrics_verified": audit.get("cpu_decision_forward_verified", False)}
            if len(rr) < 50: audit["shortfalls"].append(f"{sid}: {len(rr)}/50 explanations; {flagged} flagged windows; no padding")
            clean = P.clean_series(raw); col = C.PARAMETERS["00095"]
            observed_sc[sid] = f"{clean[col].min():.3g}-{clean[col].max():.3g} (observed)"
            prepared[sid], detections[sid], scores[sid], chosen[sid] = saved, det, store, aa
            all_records.extend(rr)
        except Exception as error:
            check(f"{sid}:station_audit", False, error=f"{type(error).__name__}: {error}")

    try:
        check("all_available_station_audits_present", set(prepared) == set(available))
        table_check("table1_raw_clean_counts", P.station_table(prepared), "table1_stations.csv", ("USGS_ID",))
        table_check("table3_original_metrics", results_to_table3(detections), "table3_detection_performance.csv", ("station_id", "Model"))
        evaluated = E.evaluate_many(all_records)
        table_check("actual_per_explanation_scores", evaluated, "explanation_scores_all.csv", ("station_id", "rank"))
        table_check("table4_original_aggregation", E.table4_explanation_quality(evaluated), "table4_explanation_quality.csv", ("station_id",))
        ab = load(C.EXPLANATIONS_DIR / f"ablation_{C.PRIMARY_STATION}.json")
        expected_ab = [(r["rank"], r["window_index"]) for r in chosen[C.PRIMARY_STATION][:5]]
        ab_valid = set(ab) == set(C.ABLATION_CONFIGS) and all(
            [(r["rank"], r["window_index"]) for r in ab.get(cfg, [])] == expected_ab and
            same_context(ab.get(cfg, []), chosen[C.PRIMARY_STATION][:5]) and
            all(driver.good(r) for r in ab.get(cfg, [])) for cfg in C.ABLATION_CONFIGS)
        check("ablation_same_real_windows_four_valid_conditions", ab_valid)
        audit["ablation"] = {"target_per_condition": 5, "actual_per_condition": {k: len(v) for k, v in ab.items()},
                             "full_5_by_4_target_met": ab_valid and all(len(v) == 5 for v in ab.values())}
        if not audit["ablation"]["full_5_by_4_target_met"]: audit["shortfalls"].append("Ablation target 5 x 4 not fully met")
        table_check("table5_original_ablation_scores", E.table5_ablation(ab), "table5_ablation.csv", ("Configuration",))
        comparison = load(C.EXPLANATIONS_DIR / f"llm_comparison_{C.PRIMARY_STATION}.json")
        expected_comp = [(r["rank"], r["window_index"]) for r in chosen[C.PRIMARY_STATION][:50]]
        paired_ok = set(comparison) == {C.LLM_PRIMARY, C.LLM_COMPARISON} and all(
            [(r["rank"], r["window_index"]) for r in comparison.get(model, [])] == expected_comp and
            same_context(comparison.get(model, []), chosen[C.PRIMARY_STATION][:50]) and
            all(driver.good(r) and r.get("llm_model") == model for r in comparison.get(model, []))
            for model in (C.LLM_PRIMARY, C.LLM_COMPARISON))
        check("comparison_both_models_same_actual_ranks_no_padding", paired_ok)
        audit["comparison"] = {"target_per_model": 50, "actual_per_model": {k: len(v) for k, v in comparison.items()},
                               "same_real_windows": paired_ok, "no_padding": paired_ok,
                               "full_50_pair_target_met": paired_ok and len(expected_comp) == 50}
        if len(expected_comp) < 50: audit["shortfalls"].append(f"Comparison uses {len(expected_comp)}/50 real paired windows")
        summary, paired = E.table6_llm_comparison(comparison)
        table_check("table6_original_comparison_scores", summary, "table6_llm_comparison.csv")
        table_check("table6_actual_paired_differences", paired, "table6_paired_differences.csv", index=True)
        audit["comparison"]["wins_ties_losses"] = paired.attrs
        events = {sid: E.extreme_events(sd) for sid, sd in prepared.items()}
        # Original Table 7 intentionally leaves Total/Dominant Parameter blank.
        # Only this CSV preserves empty fields; numeric cells still face full value checks.
        table_check("table7_original_statistical_extreme_counts", E.table7_extreme_events(events),
                    "table7_extreme_events.csv", ("Station",))
        snap = driver.snapshot(); frozen = load(run / "provenance/kb_snapshot.json")
        index_manifest = load(run / "provenance/kb_index.json")
        check("kb_frozen_25_source_hashes", snap["document_count"] == 25 and snap["snapshot_sha256"] == frozen["snapshot_sha256"])
        expected_sources = {Path(x["path"]).name for x in snap["files"]}
        import chromadb
        from chromadb.config import Settings
        client = chromadb.PersistentClient(path=str(C.CHROMA_DB_DIR), settings=Settings(anonymized_telemetry=False))
        collection = client.get_collection(C.CHROMA_COLLECTION, embedding_function=None)
        metadatas = collection.get(include=["metadatas"])["metadatas"]
        source_counts = Counter(m.get("source") for m in metadatas)
        check("kb_25_unique_indexed_sources", len(expected_sources) == 25 and set(source_counts) == expected_sources and
              collection.count() == index_manifest["indexed_chunks"])
        expected_calls = {"explanations": len(all_records),
            "ablation": sum(len(ab.get(cfg, [])) for cfg in ("Full Pipeline", "LLM + RAG")),
            "llm_comparison": sum(len(v) for v in comparison.values())}
        audit["retrieval_audit"] = inspect_retrieval_traces(run, expected_calls, expected_sources, C.RETRIEVER_K)
        check("actual_retrieval_call_counts_with_explicit_retry_evidence", audit["retrieval_audit"]["call_counts_with_retry_evidence_valid"])
        check("retrieved_six_chunks_from_frozen_25_source_inventory", audit["retrieval_audit"]["all_calls_have_k_chunks_from_frozen_source_inventory"])
        check("same_query_ordered_context_invariant_across_all_stages", audit["retrieval_audit"]["same_query_context_fingerprint_singleton_across_all_stages"])
        vector_path = Path(C.CHROMA_DB_DIR).resolve()  # The runner's compatibility override is authoritative.
        check("chroma_actual_runner_path_and_original_index_parameters", vector_path.drive.upper() == "D:" and
            str(vector_path).isascii() and Path(index_manifest["vector_store_path"]).resolve() == vector_path and
            index_manifest.get("windows_ascii_path_workaround") is True and index_manifest["chunk_size"] == C.CHUNK_SIZE and
            index_manifest["chunk_overlap"] == C.CHUNK_OVERLAP and index_manifest["embedding"] == C.EMBEDDING_MODEL and
            index_manifest["retriever_k"] == C.RETRIEVER_K and index_manifest["fetch_k"] == C.RETRIEVER_FETCH_K and
            index_manifest["lambda"] == C.RETRIEVER_LAMBDA)
        compatibility_path = run / index_manifest["compatibility_evidence"]
        audit["knowledge_base"] = {"documents": snap["document_count"], "unique_indexed_sources": len(source_counts),
            "indexed_chunks": collection.count(), "chunks_per_source": dict(source_counts), "snapshot_sha256": snap["snapshot_sha256"],
            "vector_store_path": str(vector_path), "windows_ascii_path_workaround": True,
            "path_workaround_evidence": {"path": str(compatibility_path), "sha256": digest(compatibility_path)},
            "author_original_source_bytes_verified": False}
        client._system.stop()  # Close only this process's embedded reader before hashing durable files.
        audit["vector_store_artifact_hashes"] = [{"path": str(p), "relative_to_vector_store": str(p.relative_to(vector_path)),
            "bytes": p.stat().st_size, "sha256": digest(p)} for p in sorted(vector_path.rglob("*"))
            if p.is_file() and (p.suffix.lower() == ".bin" or p.name == "chroma.sqlite3")]
        check("actual_ascii_hnsw_files_present", any(x["path"].endswith(".bin") for x in audit["vector_store_artifact_hashes"]))
    except Exception as error:
        check("evaluation_or_kb_audit", False, error=f"{type(error).__name__}: {error}")

    continuity_path = run / "provenance/test_window_timestamp_continuity_audit.json"
    if continuity_path.is_file():
        continuity = load(continuity_path); continuity_hash_checks = []
        for station in continuity["stations"]:
            for entry in station["input_hashes"]:
                p = (run / entry["path"]).resolve()
                valid = p.is_relative_to(run) and p.is_file() and p.stat().st_size == entry["bytes"] and digest(p) == entry["sha256"]
                continuity_hash_checks.append({"path": entry["path"], "matched": valid})
        continuity_ok = (continuity["source_commit_sha"] == source_manifest["commit_sha"] and
            len(continuity_hash_checks) == 12 and all(x["matched"] for x in continuity_hash_checks) and
            all(s["station_id"] in prepared and s["test_window_count"] == len(prepared[s["station_id"]].test) and
                s["selected_explanation_windows"] == len(chosen[s["station_id"]]) for s in continuity["stations"]))
        audit["timestamp_continuity"] = {"path": str(continuity_path), "sha256": digest(continuity_path),
            "criterion": continuity["criterion"], "stations": continuity["stations"],
            "input_hash_checks": continuity_hash_checks, "original_window_formation_unchanged": True}
        check("timestamp_continuity_evidence_matches_current_artifacts", continuity_ok)
        audit["warnings"].append({"kind": "source_windows_bridge_excluded_time_intervals",
            "summary": continuity["conclusion"], "evidence": str(continuity_path),
            "selected_windows_crossing_non_15_minute_intervals": sum(s["selected_explanation_windows_crossing_non_15_minute_interval"] for s in continuity["stations"])})

    if any(not item["passed"] for item in audit["checks"]):
        audit["artifact_hashes"] = artifact_hashes()
        audit["status"] = "failed_verification_no_figures_exported"
        write_audit(); print(json.dumps({"status": audit["status"], "audit": str(audit_path)})); return 1

    ns = {sid: len([r for r in all_records if r["station_id"] == f"USGS-{sid}"]) for sid in available}
    ns_text = "; ".join(f"{C.STATIONS[s]['short']} N={ns[s]}" if s in ns else f"{s} N/A" for s in expected_sites)
    base_labels = dict(F.STATION_LABELS)
    primary_threshold = detections[C.PRIMARY_STATION]["models"]["PatchTST"]

    def save_review(fig, name, out_dir, formats=("png",)):
        for text in fig.findobj(match=Text):
            value = text.get_text().replace("Regulatory\nAccuracy", "Regulatory\npattern score").replace(
                "Regulatory Accuracy", "Regulatory pattern score").replace("Reg. Accuracy", "Reg. pattern score")
            if name == "fig01_station_map": value = value.replace("USGS 03351000", "USGS 03353200")
            text.set_text(value)
        if name == "fig06_timeseries":
            ax = fig.axes[-1]
            for line in ax.lines:
                if line.get_label().startswith("Threshold"):
                    line.set_label(f"Selected threshold: {primary_threshold['threshold']:.6g} ({primary_threshold['threshold_rule']})")
            ax.set_xlabel("Surviving test-sample index (excluded time gaps are concatenated)")
            ax.legend(loc="upper right", fontsize=8)
        if name == "fig07_explanation_quality":
            for ax in fig.axes:
                if "Explanation Quality Heatmap" in ax.get_title(): ax.set_title("(a) Explanation Quality Heatmap (actual N per site)")
                if "Per-Dimension Scores" in ax.get_title(): ax.set_title("(c) Per-Dimension Scores with SD (actual N in legend)")
        if name == "fig10_best_model": fig.axes[0].set_ylim(0, 1.10)
        note = "Local reproduction; observed results only. +/-3 sigma statistical reference labels.\n" + ns_text
        note += "\n03353200 = Eagle Creek (author supplement: White River); not main-text 03351000."
        if name in ("fig07_explanation_quality", "fig08_llm_comparison"):
            note += "\nAutomatic text scores are regex/pattern checks, not expert regulatory or causal validation."
        if name == "fig05_reconstruction_error":
            note += "\nPanel (a): original visualization clips errors to 0.2; full actual scores retained in NPZ files."
        if name == "fig06_timeseries":
            note += "\nOriginal 96-sample windows may bridge excluded gaps; contiguous 24-hour coverage is not assumed."
        fig.text(0.5, -0.025, note, ha="center", va="top", fontsize=7)
        target = Path(out_dir) / f"{name}.png"; target.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(target, bbox_inches="tight"); F.plt.close(fig)
        audit["figures"].append({"figure": name, "path": str(target), "sha256": digest(target), "format": "PNG",
                                  "source": "original wqrag.figures function plus display-only annotation"})
        return [target]

    original_save = F._save
    F._save = save_review
    audit["display_corrections"] = ["actual per-site N and N/A for missing sites",
        "selected numeric threshold/rule instead of fixed alpha legend", "best-F1 axis includes values above 0.95",
        "automatic regulatory accuracy labeled as regex/pattern score",
        "explicit Eagle/author-White ID mapping with official Eagle coordinates",
        "observed clean-data conductivity ranges on map; original offline plain-axes map fallback",
        "original panel-a error clipping at 0.2 disclosed"]
    try:
        metadata_path = args.eagle_metadata or run / "provenance/station_metadata_03353200.json"
        metadata = load(metadata_path) if metadata_path.is_file() else None
        eagle_verified = bool(metadata and str(metadata.get('station_id')) == '03353200' and metadata.get('source_url')
                              and all(isinstance(metadata.get(k), (int, float)) and math.isfinite(metadata[k]) for k in ('lat', 'lon'))
                              and -90 <= metadata['lat'] <= 90 and -180 <= metadata['lon'] <= 180)
        if eagle_verified:
            C.STATIONS["03353200"].update(lat=float(metadata["lat"]), lon=float(metadata["lon"]))
            audit["station_map_eagle_coordinate_evidence"] = {"path": str(metadata_path), "sha256": digest(metadata_path), **metadata}
        map_sites = [s for s in available if s != "03353200" or eagle_verified]
        if "03353200" in available and not eagle_verified: audit["shortfalls"].append("Eagle map position N/A: official metadata absent; White coordinates not reused")
        absent = object()
        original_order, original_white = C.STATION_ORDER, C.STATIONS.get("03351000", absent)
        cartopy_before = sys.modules.get("cartopy", absent)
        try:
            # The original map has a fixed offset key for 03351000. Carry the true
            # Eagle coordinates/name through that display key, then relabel its ID.
            C.STATIONS["03351000"] = dict(C.STATIONS["03353200"])
            for sid in map_sites: C.STATIONS[sid]["sc_range"] = observed_sc[sid]
            C.STATIONS["03351000"]["sc_range"] = observed_sc.get("03353200", "N/A")
            C.STATION_ORDER = ["03351000" if sid == "03353200" else sid for sid in map_sites]
            sys.modules["cartopy"] = None  # Original offline plain-axes fallback; no new geodata downloads.
            F.fig01_station_map(C.FIGURES_DIR)
        finally:
            C.STATION_ORDER = original_order
            if original_white is absent: C.STATIONS.pop("03351000", None)
            else: C.STATIONS["03351000"] = original_white
            if cartopy_before is absent: sys.modules.pop("cartopy", None)
            else: sys.modules["cartopy"] = cartopy_before
        t3 = pd.read_csv(C.TABLES_DIR / "table3_detection_performance.csv", dtype={"station_id": str})
        F.fig03_detection_performance(t3, C.FIGURES_DIR)
        F.fig04_training_curves(detections[C.PRIMARY_STATION], C.FIGURES_DIR)
        plot_scores = {s: {"test": z["PatchTST_test"], "labels": z["labels"],
            "threshold": detections[s]["models"]["PatchTST"]["threshold"]} for s, z in scores.items()}
        F.fig05_reconstruction_error(plot_scores, C.FIGURES_DIR)
        sd = prepared[C.PRIMARY_STATION]
        F.fig06_timeseries(dict(columns=sd.columns, test_series=sd.test_series, mean=sd.mean, std=sd.std,
                              name=C.STATIONS[C.PRIMARY_STATION]["name"]), plot_scores[C.PRIMARY_STATION]["test"],
                          primary_threshold["threshold"], C.FIGURES_DIR)
        F.STATION_LABELS = {s: f"{base_labels[s]} (N={ns[s]})" if s in ns else f"{base_labels[s]} (N/A)" for s in expected_sites}
        F.fig07_explanation_quality(evaluated, C.FIGURES_DIR)
        F.STATION_LABELS = base_labels
        F.fig08_llm_comparison(summary, paired, C.FIGURES_DIR)
        F.fig09_confusion_matrices(t3, C.FIGURES_DIR)
        F.fig10_best_model(t3, C.FIGURES_DIR)
        check("nine_original_real_data_figures_exported", len(audit["figures"]) == 9)
    except Exception as error:
        check("figure_export", False, error=f"{type(error).__name__}: {error}")
    finally:
        F.STATION_LABELS = base_labels
        F._save = original_save
    audit["artifact_hashes"] = artifact_hashes()
    audit["paper_sample_targets_met"] = (len(available) == 4 and all(ns.get(s) == 50 for s in expected_sites) and
        audit["ablation"]["full_5_by_4_target_met"] and audit["comparison"]["full_50_pair_target_met"])
    audit["status"] = "failed_verification" if any(not x["passed"] for x in audit["checks"]) else (
        "validated_with_shortfalls" if audit["shortfalls"] else "validated")
    write_audit(); print(json.dumps({"status": audit["status"], "figures": len(audit["figures"]), "audit": str(audit_path)}, ensure_ascii=False))
    return 1 if audit["status"].startswith("failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())









