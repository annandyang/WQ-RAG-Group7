#!/usr/bin/env python
"""Verify completed Clackamas baseline outputs and export factual report assets.

Run after training:
    ./.venv/Scripts/python.exe ./summarize_baseline.py
No training, source edits, simulated curves or performance-improvement claims.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source" / "WQ-RAG-master"
DEFAULT_RUN = ROOT / "runs" / "baseline_14211010_2021-01-01_2024-12-31_e100"
COMMIT = "a844eeac24de096ee065ec682b517ebb1e2cd82d"
MODELS = ("PatchTST", "LSTM-AE", "IF", "OC-SVM")
sys.dont_write_bytecode = True


def require(condition, message):
    if not condition:
        raise ValueError(message)


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def metrics_equal(left, right):
    if left is None or right is None:
        return left is None and right is None
    left, right = float(left), float(right)
    if math.isnan(left) or math.isnan(right):
        return math.isnan(left) and math.isnan(right)
    if math.isinf(left) or math.isinf(right):
        return left == right
    return math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-12)


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="")
    os.replace(temporary, path)


def verify_source():
    manifest = json.loads((ROOT / "source_tree_manifest.json").read_text(encoding="utf-8"))
    require(manifest["commit_sha"] == COMMIT, "Unexpected source commit in manifest")
    count = 0
    for entry in manifest["entries"]:
        if entry["type"] != "blob":
            continue
        payload = (SOURCE / entry["path"]).read_bytes()
        digest = hashlib.sha1(b"blob " + str(len(payload)).encode("ascii") + b"\0" + payload).hexdigest()
        require(digest == entry["sha"], f"Source blob differs: {entry['path']}")
        count += 1
    require(count == 61, f"Expected 61 tracked source blobs, found {count}")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, default=DEFAULT_RUN)
    args = parser.parse_args()
    run = args.run_root.resolve()
    require(ROOT.drive.upper() == "D:" and run.drive.upper() == "D:", "All output paths must be on D:")
    paths = {
        "detection": run / "results" / "detection_14211010.json",
        "scores": run / "results" / "scores_14211010.npz",
        "processed": run / "data" / "processed" / "station_14211010.npz",
    }
    missing = [str(path) for path in paths.values() if not path.is_file()]
    require(not missing, "Final baseline inputs are not ready; wait for training to finish. Missing: " + "; ".join(missing))
    source_count = verify_source()

    sys.path.insert(0, str(SOURCE))
    import numpy as np
    import pandas as pd
    from wqrag import config as C
    from wqrag.detection import detection_metrics
    from wqrag.preprocessing import StationData

    detection = json.loads(paths["detection"].read_text(encoding="utf-8"))
    sd = StationData.load(paths["processed"])
    require(sd.station_id == "14211010" and detection["station_id"] == "14211010", "Wrong station")
    require(tuple(sd.columns) == tuple(C.PARAM_ORDER), "Unexpected parameter order")
    counts, positives = {}, {}
    for split in ("train", "val", "test"):
        windows, saved = getattr(sd, split), getattr(sd, split + "_labels")
        derived = (np.abs(windows).max(axis=(1, 2)) > C.LABEL_SIGMA).astype(int)
        require(np.array_equal(saved, derived), f"Saved {split} labels differ from the original sigma rule")
        counts[split], positives[split] = len(windows), int(np.count_nonzero(saved == 1))

    verified, histories = {}, {}
    with np.load(paths["scores"], allow_pickle=False) as stored:
        labels = stored["labels"]
        n = len(labels)
        require(labels.ndim == 1 and n == 870, f"Expected full-run label length 870, got {labels.shape}")
        require(np.isin(labels, (0, 1)).all(), "Test labels are not binary")
        require(np.array_equal(labels, sd.test_labels), "Scores labels differ from processed labels")
        require(n == len(sd.test) == detection["n_test"], "Test lengths disagree")
        positive_count = int(np.count_nonzero(labels == 1))
        for name in MODELS:
            require(name in detection["models"], f"Final model result is missing: {name}")
            saved = detection["models"][name]
            predictions = stored[name + "_pred"]
            require(predictions.shape == labels.shape and np.isin(predictions, (0, 1)).all(),
                    f"{name}: prediction shape/values invalid")
            scores = stored[name + "_test"] if name in ("PatchTST", "LSTM-AE") else None
            if scores is not None:
                require(scores.shape == labels.shape and np.isfinite(scores).all(), f"{name}: invalid scores")
            measured = detection_metrics(labels, predictions, scores=scores)
            for key, value in measured.items():
                require(key in saved and metrics_equal(value, saved[key]), f"{name}: JSON metric mismatch for {key}")
            require(measured["TP"] + measured["FN"] == positive_count, f"{name}: positive count mismatch")
            require(sum(measured[key] for key in ("TP", "FP", "FN", "TN")) == n, f"{name}: confusion total mismatch")
            history = {}
            if scores is not None:
                tr, va = list(saved["train_loss"]), list(saved["val_loss"])
                require(len(tr) == len(va) > 0 and np.isfinite(tr).all() and np.isfinite(va).all(),
                        f"{name}: incomplete/nonfinite loss history")
                require(1 <= saved["best_epoch"] <= len(tr), f"{name}: invalid best epoch")
                require(math.isfinite(saved["train_seconds"]) and saved["train_seconds"] >= 0,
                        f"{name}: invalid training duration")
                histories[name] = (tr, va)
                history = {"epochs_recorded": len(tr), "best_epoch": saved["best_epoch"],
                           "train_seconds": saved["train_seconds"]}
            verified[name] = {"metrics": measured, "epochs_recorded": history.get("epochs_recorded"),
                              "best_epoch": history.get("best_epoch"), "train_seconds": history.get("train_seconds")}

    paper_path = SOURCE / "paper_results" / "table3_detection_performance.csv"
    paper = pd.read_csv(paper_path, dtype={"station_id": str})
    rows = []
    for name in MODELS:
        matches = paper[(paper["station_id"] == "14211010") & (paper["Model"] == name)]
        require(len(matches) == 1, f"Paper reference row missing/ambiguous: {name}")
        reference = matches.iloc[0]
        paper_n = int(sum(reference[key] for key in ("TP", "FP", "FN", "TN")))
        paper_positive = int(reference["TP"] + reference["FN"])
        row = {"station_id": "14211010", "Model": name, "paper_N": paper_n, "run_N": n,
               "paper_positive_count": paper_positive, "run_positive_count": positive_count,
               "labels_not_aligned": paper_n != n or paper_positive != positive_count,
               "comparison_scope": "descriptive_only; ground_truth_labels_not_aligned"}
        require(row["labels_not_aligned"], "Review label alignment before using this full-run comparison")
        for key in ("Precision", "Recall", "F1", "AUC"):
            row["paper_" + key] = reference[key]
            row["run_" + key] = verified[name]["metrics"][key]
        rows.append(row)

    tables = run / "results" / "tables"
    figures = run / "results" / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    os.environ["MPLCONFIGDIR"] = str(ROOT / "cache" / "matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), layout="constrained")
    for ax, name in zip(axes, ("PatchTST", "LSTM-AE")):
        train_loss, val_loss = histories[name]
        epochs = np.arange(1, len(train_loss) + 1)
        ax.plot(epochs, train_loss, label="Train", linewidth=1.5)
        ax.plot(epochs, val_loss, label="Validation", linewidth=1.5)
        ax.set(title=name, xlabel="Epoch", ylabel="Reconstruction MSE")
        ax.grid(alpha=0.25)
        ax.legend()
    fig.suptitle("Clackamas (USGS 14211010), 2021-2024 | CPU | source " + COMMIT[:8]
                 + "\nWindows: train=" + str(counts["train"]) + ", validation=" + str(counts["val"])
                 + ", test=" + str(counts["test"]), fontsize=12)
    plot = figures / "training_curves_14211010.png"
    temporary_plot = plot.with_name(plot.name + ".tmp")
    fig.savefig(temporary_plot, format="png", dpi=180)
    plt.close(fig)
    os.replace(temporary_plot, plot)

    comparison = tables / "comparison_with_paper.csv"
    write_text(comparison, pd.DataFrame(rows).to_csv(index=False))
    summary_path = run / "results" / "reproduction_summary.json"
    summary = {
        "schema_version": 1, "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "station_id": sd.station_id, "station_name": sd.name, "period": [C.START_DATE, C.END_DATE],
        "source_commit_sha": COMMIT, "source_blob_count_verified": source_count, "run_root": str(run),
        "counts": {"raw_rows": sd.n_raw_rows, "clean_rows": sd.n_clean_rows,
                   "windows": counts, "positive_windows": positives,
                   "negative_windows": {key: counts[key] - positives[key] for key in counts}},
        "label_sigma": C.LABEL_SIGMA, "models": verified,
        "validation": {"processed_labels_recomputed_from_windows": True, "scores_labels_match_processed": True,
                       "test_length_verified": n, "test_positive_count_derived_from_labels": positive_count,
                       "all_four_model_metrics_match_detection_json": True,
                       "all_confusion_totals_and_positive_counts_match_labels": True,
                       "loss_curves_use_only_recorded_train_and_validation_losses": True},
        "paper_comparison": {"reference_file": str(paper_path), "labels_not_aligned": True,
                             "performance_improvement_claim_permitted": False,
                             "interpretation": "Different test-label counts; metrics are descriptive, not evidence of improvement."},
        "artifacts": {"comparison_csv": str(comparison), "training_curves_png": str(plot)},
    }
    write_text(summary_path, json.dumps(json_safe(summary), ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"status": "verified", "models": len(verified), "N": n, "positive_count": positive_count,
                      "summary": str(summary_path), "comparison": str(comparison), "plot": str(plot)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Baseline summary failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
