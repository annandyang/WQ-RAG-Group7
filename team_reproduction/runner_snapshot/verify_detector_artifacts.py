"""Independently verify persisted WQ-RAG detectors by CPU forward passes.
The stdlib parent observes the Torch worker's real exit code before publishing
passed evidence. No training, threshold change, or synthetic test data is used. CPU/GPU score
differences are reported for all eight models; numerical differences are not hidden.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent
RTOL, ATOL = 1e-4, 1e-6


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""): h.update(block)
    return h.hexdigest()


def clean(obj):
    if isinstance(obj, dict): return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)): return [clean(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj): return None
    if hasattr(obj, "item"): return clean(obj.item())
    if isinstance(obj, Path): return str(obj)
    return obj


def write(obj, path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(clean(obj), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def worker(run, output):
    import full_reproduction as D  # Apply the explicit author-supplement alias first.
    import numpy as np
    import torch
    from wqrag.preprocessing import StationData
    from wqrag.detection import detection_metrics, score_windows
    from wqrag.models import build_model
    C = D.C
    result = dict(status="running", run_root=str(run), device="cpu", python=sys.executable,
                  torch=torch.__version__, cuda_version=torch.version.cuda, rtol=RTOL, atol=ATOL,
                  model_records=[], metrics=[], artifact_hashes=[], helper_sha256=sha(__file__),
                  source_manifest_sha256=sha(ROOT / "source_tree_manifest.json"),
                  metrics_basis="Saved labels/predictions and saved continuous-score AUC; CPU score equivalence is checked separately",
                  native_shutdown_cause_fixed=False)
    try:
        assert torch.version.cuda is None, "Use the independent CPU-only PyTorch environment"
        assert torch.__version__.startswith("2.15."), "Expected the pinned CPU PyTorch 2.15 environment"
        torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS", "4")))
        result["cpu_threads"] = torch.get_num_threads()
        result["source_files_verified"] = D.verify_source()
        assert result["source_files_verified"] == 61
        result["source_commit"] = D.load_json(ROOT / "source_tree_manifest.json")["commit_sha"]
        assert D.sites() == list(D.PAPER_SITES), "All four persisted stations are required"
        hashed = set()
        for sid in D.PAPER_SITES:
            pp = C.PROCESSED_DIR / f"station_{sid}.npz"
            sp = C.RESULTS_DIR / f"scores_{sid}.npz"
            dp = C.RESULTS_DIR / f"detection_{sid}.json"
            sd = StationData.load(pp); det = D.load_json(dp)
            with np.load(sp) as archive: saved = {k: archive[k] for k in archive.files}
            assert sd.n_features == 5 and len(sd.test) == det["n_test"]
            assert np.array_equal(saved["labels"], sd.test_labels)
            for p in (pp, sp, dp, C.RAW_DATA_DIR / f"station_{sid}.csv"):
                if p not in hashed:
                    result["artifact_hashes"].append(dict(path=str(p.relative_to(run)), bytes=p.stat().st_size, sha256=sha(p))); hashed.add(p)
            for name in C.MODEL_ORDER:
                prediction = saved[f"{name}_pred"]
                assert prediction.shape == sd.test_labels.shape and set(np.unique(prediction)).issubset({0, 1})
                score = saved[f"{name}_test"] if name in ("PatchTST", "LSTM-AE") else None
                metrics = detection_metrics(sd.test_labels, prediction, score)
                passed = all((v is None and det["models"][name].get(k) is None) or
                    (v is not None and det["models"][name].get(k) is not None and
                     np.isclose(v, det["models"][name][k], rtol=1e-9, atol=1e-12, equal_nan=True)) for k, v in metrics.items())
                result["metrics"].append(dict(station_id=sid, model=name, passed=bool(passed), recomputed=metrics))
                assert passed, f"Stored metric/confusion mismatch: {sid} {name}"
                if score is None: continue
                theta = det["models"][name]["threshold"]
                assert np.array_equal(prediction, (score > theta).astype(int))
                weight = C.MODELS_DIR / f"{name}_{sid}.pt"
                state = torch.load(weight, map_location="cpu", weights_only=True)
                model = build_model(name, 5); model.load_state_dict(state, strict=True)
                cpu_score = score_windows(model, sd.test, device="cpu")
                assert cpu_score.shape == score.shape and np.isfinite(cpu_score).all()
                absolute = np.abs(cpu_score.astype(np.float64) - score.astype(np.float64))
                equivalent = bool(np.allclose(cpu_score, score, rtol=RTOL, atol=ATOL))
                cpu_prediction = (cpu_score > theta).astype(int)
                result["model_records"].append(dict(station_id=sid, model=name, N=len(score), allclose=equivalent,
                    max_abs_difference=float(absolute.max(initial=0)),
                    max_relative_difference=float((absolute / np.maximum(np.abs(score), 1e-12)).max(initial=0)),
                    relative_denominator_floor=1e-12, cpu_predictions_with_saved_threshold_equal=bool(np.array_equal(cpu_prediction, prediction)),
                    cpu_prediction_disagreements=int((cpu_prediction != prediction).sum()),
                    cpu_metrics_with_saved_threshold=detection_metrics(sd.test_labels, cpu_prediction, cpu_score),
                    stored_gpu_metrics=metrics,
                    auc_absolute_difference=float(abs(detection_metrics(sd.test_labels, cpu_prediction, cpu_score)["AUC"] - metrics["AUC"])),
                    weight_path=str(weight.relative_to(run)), weight_sha256=sha(weight), weights_only=True, map_location="cpu"))
                result["artifact_hashes"].append(dict(path=str(weight.relative_to(run)), bytes=weight.stat().st_size, sha256=sha(weight)))
                print(json.dumps(result["model_records"][-1]), flush=True)
                # Keep the original strict tolerance and continue through all models; report every mismatch.
                del model, state
        result["models_tested"] = len(result["model_records"])
        result["models_verified"] = sum(x["allclose"] for x in result["model_records"])
        result["metrics_verified"] = sum(x["passed"] for x in result["metrics"])
        assert result["models_tested"] == 8 and result["metrics_verified"] == 16
        result["sanity_checks_passed"] = True
        result["strict_numeric_tolerance_passed"] = result["models_verified"] == 8
        result["classification_exact_models"] = sum(x["cpu_predictions_with_saved_threshold_equal"] for x in result["model_records"])
        result["classification_disagreement_windows"] = sum(x["cpu_prediction_disagreements"] for x in result["model_records"])
        result["numerical_equivalence_claim"] = "Original strict np.allclose tolerance results reported; no bitwise or cross-device equality claim"
        result["status"] = "passed" if result["strict_numeric_tolerance_passed"] else "completed_with_numerical_differences"
    except Exception as error:
        result.update(status="failed", error=f"{type(error).__name__}: {error}")
    result["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    write(result, output)
    return 0 if result["status"] in ("passed", "completed_with_numerical_differences") else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-root", type=Path, default=ROOT / "runs/full_reproduction_20261202")
    ap.add_argument("--worker", type=Path, default=None, help=argparse.SUPPRESS)
    args = ap.parse_args(); run = args.run_root.resolve()
    if run.drive.upper() != "D:" or not run.is_relative_to(ROOT): raise RuntimeError("D: reproduction path required")
    sys.dont_write_bytecode = True
    os.environ["WQRAG_ROOT"] = str(run)
    for key, rel in {"TEMP":"tmp", "TMP":"tmp", "TMPDIR":"tmp", "MPLCONFIGDIR":"cache/matplotlib",
                     "XDG_CACHE_HOME":"cache/xdg", "TORCH_HOME":"cache/torch", "CUDA_CACHE_PATH":"cache/cuda"}.items():
        directory = ROOT / rel; directory.mkdir(parents=True, exist_ok=True); os.environ[key] = str(directory)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    if args.worker is not None:
        target = args.worker.resolve()
        if not target.is_relative_to(run / 'provenance'): raise RuntimeError('Worker evidence must remain in this D: run provenance directory')
        return worker(run, target)
    prov = run / "provenance"; prov.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"-{os.getpid()}"
    output = prov / f"cpu_weight_forward_{stamp}.worker.json"
    stdout = prov / f"cpu_weight_forward_{stamp}.stdout.log"; stderr = prov / f"cpu_weight_forward_{stamp}.stderr.log"
    command = [sys.executable, str(Path(__file__).resolve()), "--run-root", str(run), "--worker", str(output)]
    started = datetime.now(timezone.utc).isoformat(); before = time.monotonic()
    print(json.dumps(dict(event="cpu_weight_worker_starting", command=command, stdout=str(stdout), stderr=str(stderr))), flush=True)
    with stdout.open("w", encoding="utf-8") as out, stderr.open("w", encoding="utf-8") as err:
        proc = subprocess.run(command, cwd=str(ROOT), env=os.environ.copy(), stdout=out, stderr=err,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    result = json.loads(output.read_text(encoding="utf-8")) if output.is_file() else dict(status="failed", error="CPU worker did not produce evidence")
    result.update(command=command, outer_command=[sys.executable, *sys.argv], started_at_utc=started,
                  elapsed_seconds=time.monotonic()-before, exit_code=proc.returncode,
                  observed_worker_exit_code=proc.returncode, observed_worker_exit_hex=f"0x{proc.returncode & 0xffffffff:08X}",
                  process_exit_observed_by="stdlib-only parent after subprocess.run returned", worker_evidence=str(output),
                  stdout_log=str(stdout), stderr_log=str(stderr))
    if proc.returncode != 0: result["status"] = "failed"
    proof = prov / "cpu_weight_forward_verification.json"; write(result, proof)
    print(json.dumps(dict(status=result["status"], observed_worker_exit_code=proc.returncode, proof=str(proof))), flush=True)
    return 0 if result["status"] in ("passed", "completed_with_numerical_differences") and proc.returncode == 0 else 1


if __name__ == "__main__": raise SystemExit(main())


