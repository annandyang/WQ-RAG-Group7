"""Prepare the preselected 2024 Q1 Eagle Creek temporal holdout without training."""
import argparse
from dataclasses import replace
import math
from pathlib import Path
import sys

from wqverify.common import PARAMS, dump, file_sha, load, new_dir
from wqverify.facts import validate_case
from wqverify.grouping import construct_groups, continuous


STATION = "03353200"
START = "2024-01-01"
END = "2024-03-31"
MONTHS = ("2024-01", "2024-02", "2024-03")
LIMIT = 8
SOURCE_COLUMNS = {
    "Temperature_C": "312193_00010",
    "Conductivity_uScm": "312203_00095",
    "DO_mgL": "312185_00300",
    "pH": "311036_00400",
    "Turbidity_FNU": "247903_63680",
}
FROZEN_WEIGHT_SHA = "2033b84cafff277e19bcb207ae166e8dfb452349f19c2a16e7a2ba6283ef0d1a"


def load_quarter(baseline, pandas, parse_rdb, columns):
    inventory = baseline / f"download_completeness_{STATION}.json"
    records = {row["month"]: row for row in load(inventory)["monthly_responses"]}
    frames = []
    files = {inventory.name: file_sha(inventory)}
    for month in MONTHS:
        source = baseline / "raw_responses" / f"station_{STATION}_{month}.rdb"
        digest = file_sha(source)
        if digest != records[month]["sha256"]:
            raise ValueError(f"RDB differs from frozen download inventory: {month}")
        raw = parse_rdb(source.read_text(encoding="utf-8"))
        if raw.empty or not raw["site_no"].eq(STATION).all():
            raise ValueError(f"Expected real observations for {STATION}: {month}")
        times = pandas.to_datetime(raw["datetime"], errors="raise")
        if not times.dt.strftime("%Y-%m").eq(month).all():
            raise ValueError(f"RDB contains a timestamp outside {month}")
        values = {
            name: pandas.to_numeric(raw[SOURCE_COLUMNS[name]], errors="coerce").to_numpy()
            for name in columns
        }
        frames.append(pandas.DataFrame(values, index=pandas.DatetimeIndex(times)))
        files[source.relative_to(baseline).as_posix()] = digest
    return pandas.concat(frames), files


def prepare(repo, baseline, output, device):
    # Import the authors' frozen modules from an explicit checkout.
    import numpy as np
    import pandas as pd
    import torch

    sys.path.insert(0, str(repo))
    from wqrag import config
    from wqrag.data_download import _parse_rdb
    from wqrag.detection import score_windows
    from wqrag.explainer import extract_anomalies
    from wqrag.models import build_model
    from wqrag.preprocessing import StationData, clean_series, make_windows, standardise

    if (config.WINDOW_SIZE, config.WINDOW_STRIDE) != (96, 24):
        raise ValueError("Author window configuration differs from the frozen study")
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA was requested but is unavailable")
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(42)

    processed = baseline / "data" / "processed" / f"station_{STATION}.npz"
    results = baseline / "results"
    detected = results / f"detection_{STATION}.json"
    scored = results / f"scores_{STATION}.npz"
    weights = results / "models" / f"PatchTST_{STATION}.pt"
    inputs = {p.relative_to(baseline).as_posix(): file_sha(p)
              for p in (processed, detected, scored, weights)}
    if inputs[weights.relative_to(baseline).as_posix()] != FROZEN_WEIGHT_SHA:
        raise ValueError("Checkpoint does not match the audited Eagle Creek weight")

    old = StationData.load(processed)
    if old.station_id != STATION or set(old.columns) != set(SOURCE_COLUMNS):
        raise ValueError("Station or parameters do not match the frozen archive")
    if old.test_index[-1] >= pd.Timestamp(START):
        raise ValueError("Proposed holdout overlaps the frozen explanations")
    threshold = float(load(detected)["models"]["PatchTST"]["threshold"])
    if not math.isfinite(threshold):
        raise ValueError("Frozen threshold is not finite")
    model = build_model("PatchTST", old.n_features).to(device)
    model.load_state_dict(torch.load(weights, map_location=device, weights_only=True), strict=True)
    with np.load(scored, allow_pickle=False) as saved:
        old_scores = saved["PatchTST_test"].copy()
        old_pred = saved["PatchTST_pred"].astype(bool)
    if old_scores.shape != (len(old.test),) or old_pred.shape != old_scores.shape:
        raise ValueError("Frozen score or prediction shape mismatch")
    if not np.array_equal(old_scores > threshold, old_pred):
        raise ValueError("Archived predictions disagree with the frozen threshold")
    replay = score_windows(model, old.test, device=device, batch=256)
    if not np.isfinite(replay).all():
        raise ValueError("Nonfinite checkpoint replay")
    difference = np.abs(replay.astype(np.float64) - old_scores.astype(np.float64))
    old_check = {
        "windows": len(replay),
        "saved_alerts": int(old_pred.sum()),
        "decision_disagreements": int(((replay > threshold) != old_pred).sum()),
        "max_absolute_score_delta": float(difference.max()),
        "bitwise_equal": bool(np.array_equal(replay, old_scores)),
        "historical_cpu_tolerance": {"rtol": 1e-4, "atol": 1e-6},
        "historical_cpu_tolerance_pass": bool(np.allclose(replay, old_scores, rtol=1e-4, atol=1e-6)),
        "device": device,
        "torch_version": str(torch.__version__),
    }
    if old_check["decision_disagreements"] or (device == "cuda" and not old_check["bitwise_equal"]):
        raise ValueError(f"Prior checkpoint/threshold check failed: {old_check}")

    raw, monthly_hashes = load_quarter(baseline, pd, _parse_rdb, old.columns)
    inputs.update(monthly_hashes)
    clean = clean_series(raw)
    if clean.empty or clean.index[0] < pd.Timestamp(START) or clean.index[-1] >= pd.Timestamp(END) + pd.Timedelta(days=1):
        raise ValueError("Cleaned observations do not match fixed holdout dates")
    series = standardise(clean, old.mean, old.std)
    test = make_windows(series)
    scores = score_windows(model, test, device=device, batch=256) if len(test) else np.empty(0)
    if not np.isfinite(scores).all():
        raise ValueError("Nonfinite quarter scores")
    new = replace(old, test=test, test_index=clean.index, test_series=series)
    alarms = extract_anomalies(new, scores, threshold, top_n=len(scores))
    by_index = {a["window_index"]: a for a in alarms}
    if set(by_index) != set(np.flatnonzero(scores > threshold)):
        raise ValueError("Anomaly extraction does not match natural alarms")

    all_windows = []
    alerts = []
    for index, score in enumerate(scores):
        part = clean.index[index * 24:index * 24 + 96]
        times = [str(t) for t in part]
        eligible = continuous(times)
        row = {"station_id": STATION, "window_index": index, "score": float(score),
               "start": times[0], "end": times[-1], "continuous": eligible,
               "above_threshold": bool(score > threshold)}
        all_windows.append(row)
        if row["above_threshold"]:
            alerts.append(dict(row, times=times))
    # Existing grouping implements shared endpoints and the exact representative tie rule.
    groups, _, _ = construct_groups(alerts, set(), expected={STATION: (0, 0, 0, 0)})
    candidates = []
    raw_unique = raw.loc[~raw.index.duplicated(keep="first")]
    for number, group in enumerate(groups, start=1):
        case_id = f"{STATION}-Q1-2024-G{number:03d}"
        group.update(group_id=case_id, selected=number <= LIMIT)
        if not group["selected"]:
            continue
        a = by_index[group["representative"]]
        peak = pd.Timestamp(a["timestamp"])
        observed = raw_unique.reindex([peak]).iloc[0]
        facts = [
            {"parameter": name, "unit": PARAMS[name], "value": float(clean.at[peak, name]),
             "z": a["deviations"][name], "mean": float(old.mean[j]), "std": float(old.std[j])}
            for j, name in enumerate(old.columns)
        ]
        imputed = [f["parameter"] for f in facts if f["value"] != observed[f["parameter"]]]
        candidate = {
            "case_id": case_id, "station_id": STATION, "station_name": "Eagle Creek at Zionsville, IN",
            "timestamp": a["timestamp"], "window_index": a["window_index"], "peak_step": a["peak_step"],
            "query": a["retrieval_query"], "split": "test", "kind": "real", "observations": facts,
            "detector": {"score": a["reconstruction_error"], "threshold": threshold,
                         "severity": a["severity_score"]},
            "evidence": [], "rules": [], "peak_imputed_parameters": imputed,
        }
        validate_case(candidate)
        candidates.append(candidate)

    if any(file_sha(baseline / name) != digest for name, digest in inputs.items()):
        raise ValueError("Frozen input changed while preparing the quarter")
    out = new_dir(output)
    dump(out / "windows.json", all_windows)
    dump(out / "candidates.json", candidates)
    selection = {
        "scope": "eagle_q1_2024_temporal_holdout", "station_id": STATION, "dates": [START, END],
        "clock": "naive station wall time, matching frozen preprocessing",
        "source_columns": SOURCE_COLUMNS, "inputs": inputs,
        "preparer_sha256": file_sha(Path(__file__)),
        "author_source_sha256": {name: file_sha(repo / "wqrag" / name) for name in (
            "config.py", "data_download.py", "preprocessing.py", "detection.py", "explainer.py", "models.py"
        )},
        "threshold": threshold, "frozen_test_end": str(old.test_index[-1]),
        "old_score_check": old_check,
        "policy": "Frozen PatchTST weight, training mean/std, and threshold. Form 96-point windows at 24-point stride with the author preprocessing. Retain natural alarms with 95 intervals of 900 seconds, merge overlapping or touching windows, take maximum error per group and select at most the first eight groups chronologically. No model-output-based sampling.",
        "training_performed": False, "llm_calls": 0,
        "counts": {"raw": len(raw), "clean": len(clean), "windows": len(test),
                   "continuous": sum(w["continuous"] for w in all_windows),
                   "natural_alerts": len(alerts),
                   "continuous_alerts": sum(w["continuous"] for w in alerts),
                   "groups": len(groups), "selected": len(candidates),
                   "selected_peaks_with_imputed_parameters": sum(bool(c["peak_imputed_parameters"]) for c in candidates),
                   "scores_within_old_device_delta_of_threshold": int(
                       (np.abs(scores - threshold) <= old_check["max_absolute_score_delta"]).sum())},
        "groups": groups,
        "candidates_sha256": file_sha(out / "candidates.json"),
        "windows_sha256": file_sha(out / "windows.json"),
    }
    dump(out / "selection.json", selection)
    print(selection["counts"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--repo", type=Path, required=True, help="Frozen author code checkout")
    cli.add_argument("--baseline", type=Path, required=True, help="Frozen reproduction root")
    cli.add_argument("--out", type=Path, required=True, help="New D: output directory")
    cli.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = cli.parse_args()
    out = args.out.resolve()
    if sys.platform == "win32" and out.drive.upper() != "D:":
        cli.error("--out must be on D:")
    if out.exists():
        cli.error("--out must be a new directory")
    prepare(args.repo.resolve(), args.baseline.resolve(), out, args.device)


if __name__ == "__main__":
    main()
