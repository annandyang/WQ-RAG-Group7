#!/usr/bin/env python
"""Download a complete set of monthly USGS RDB responses without editing upstream.

Usage:
    . ./env.ps1 -RunRoot ./runs/baseline_14211010_2021-01-01_2024-12-31_e100 -CpuThreads 8
    ./.venv/Scripts/python.exe ./download_full_data.py

Defaults: station 14211010, 2021-01-01..2024-12-31, four workers,
120-second read timeout and two retries after the first attempt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import requests

SUPPORT_ROOT = Path(__file__).resolve().parent
SOURCE_ROOT = SUPPORT_ROOT / "source" / "WQ-RAG-master"
sys.path.insert(0, str(SOURCE_ROOT))
from wqrag import config as C
from wqrag.data_download import NWIS_IV_URL, _month_chunks, _parse_rdb, _tidy

logging.getLogger("wqrag.data_download").setLevel(logging.ERROR)
SCHEMA_VERSION = 1
TIMESTAMP_LIMITATION = (
    "The upstream _tidy parser preserves local wall-clock datetime values, ignores "
    "the RDB tz_cd timezone field and removes duplicate local timestamps. These "
    "timestamps are NOT UTC. Original RDB responses and timezone-code counts are "
    "preserved here; no upstream timezone or preprocessing algorithm is changed."
)
THREAD_LOCAL = threading.local()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_d_path(path: Path) -> Path:
    resolved = path.resolve()
    if resolved.drive.upper() != "D:":
        raise ValueError(f"All outputs must be on D:, got {resolved}")
    return resolved


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def file_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def atomic_write(path: Path, payload: bytes) -> None:
    ensure_d_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part-" + uuid.uuid4().hex)
    with temporary.open("xb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def write_json(path: Path, value: dict) -> None:
    atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def request_url(station: str, start: str, end: str) -> str:
    return requests.Request("GET", NWIS_IV_URL, params={
        "format": "rdb", "sites": station, "parameterCd": ",".join(C.PARAMETERS),
        "startDT": start, "endDT": end, "siteStatus": "all",
    }).prepare().url


def validate_rdb(payload: bytes, station: str, start: str, end: str) -> tuple[pd.DataFrame, dict]:
    """Validate transport-complete text, RDB structure and every row before parsing."""
    if not payload or not payload.endswith(b"\n"):
        raise ValueError("Empty response or missing final newline; possible truncation")
    text = payload.decode("utf-8-sig", errors="strict")
    lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    if len(lines) < 3:
        raise ValueError("No complete RDB header/type/data rows")
    columns = lines[0].split("\t")
    if len(set(columns)) != len(columns):
        raise ValueError("Duplicate RDB column names")
    required = {"agency_cd", "site_no", "datetime", "tz_cd"}
    if not required.issubset(columns):
        raise ValueError(f"Missing required RDB columns: {sorted(required - set(columns))}")
    types = lines[1].split("\t")
    if len(types) != len(columns) or any(not re.fullmatch(r"\d+[A-Za-z]", item) for item in types):
        raise ValueError("Invalid or truncated RDB type row")
    for row_number, line in enumerate(lines[2:], 3):
        if len(line.split("\t")) != len(columns):
            raise ValueError(f"RDB row {row_number} has wrong field count; possible truncation")
    missing_codes = [code for code in C.PARAMETERS
                     if not any(col.endswith("_" + code) for col in columns)]
    if missing_codes:
        raise ValueError(f"Required parameter columns missing: {missing_codes}")
    frame = _parse_rdb(text)
    if len(frame) != len(lines) - 2 or frame.empty:
        raise ValueError("Upstream parser row count differs from validated response")
    if not frame["site_no"].eq(station).all() or not frame["agency_cd"].eq("USGS").all():
        raise ValueError("Unexpected station/agency in RDB response")
    timestamps = pd.to_datetime(frame["datetime"], errors="coerce")
    if timestamps.isna().any():
        raise ValueError("Unparseable RDB datetime values")
    if not timestamps.dt.date.between(date.fromisoformat(start), date.fromisoformat(end)).all():
        raise ValueError("RDB observations fall outside the requested month")
    meta = {
        "sha256": sha256(payload), "bytes": len(payload), "rows": len(frame),
        "first_local_datetime": str(timestamps.min()),
        "last_local_datetime": str(timestamps.max()),
        "timezone_code_counts": {str(k): int(v) for k, v in frame["tz_cd"].value_counts(dropna=False).items()},
        "parameter_codes_present": list(C.PARAMETERS),
        "columns": columns,
    }
    return frame, meta


def session() -> requests.Session:
    if not hasattr(THREAD_LOCAL, "session"):
        THREAD_LOCAL.session = requests.Session()
        THREAD_LOCAL.session.headers.update({
            "Accept-Encoding": "identity",
            "User-Agent": "WQ-RAG-monthly-reproduction/1.0 (public-USGS-data)",
        })
    return THREAD_LOCAL.session


def download_month(station: str, start: str, end: str, responses: Path,
                   retries: int, timeout: float) -> tuple[pd.DataFrame, dict]:
    month = start[:7]
    stem = f"station_{station}_{month}"
    response_file = responses / f"{stem}.rdb"
    metadata_file = responses / f"{stem}.json"
    url = request_url(station, start, end)
    if response_file.exists():
        try:
            cached = json.loads(metadata_file.read_text(encoding="utf-8"))
            if (cached.get("schema_version") != SCHEMA_VERSION or cached.get("request_url") != url
                    or cached.get("transport_read_completed") is not True):
                raise ValueError("Cache metadata does not match requested URL/schema")
            payload = response_file.read_bytes()
            if sha256(payload) != cached.get("sha256"):
                raise ValueError("Cached response SHA-256 mismatch")
            frame, checked = validate_rdb(payload, station, start, end)
            if checked["bytes"] != cached.get("bytes") or checked["rows"] != cached.get("rows"):
                raise ValueError("Cached byte/row count mismatch")
            return frame, dict(cached, reused_cache=True, revalidated_at_utc=utc_now())
        except Exception as exc:
            print(f"cache_invalid month={month} reason={str(exc)[:180]}", flush=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
            # Keep questionable old bytes for review; never promote a partial cache.
            atomic_write(responses / f"{stem}.invalid-{stamp}.rdb", response_file.read_bytes())
            if metadata_file.exists():
                atomic_write(responses / f"{stem}.invalid-{stamp}.json", metadata_file.read_bytes())

    last_error = ""
    for attempt in range(1, retries + 2):
        payload = None
        try:
            with session().get(url, timeout=(min(30.0, timeout), timeout)) as response:
                response.raise_for_status()
                payload = response.content
                encoding = response.headers.get("Content-Encoding", "identity").lower()
                advertised = response.headers.get("Content-Length")
                if advertised and encoding in ("", "identity") and len(payload) != int(advertised):
                    raise ValueError(f"Content-Length mismatch: {len(payload)} != {advertised}")
                frame, checked = validate_rdb(payload, station, start, end)
                record = dict(
                    schema_version=SCHEMA_VERSION, station=station, month=month,
                    start_date=start, end_date=end, request_url=url,
                    final_url=response.url, retrieved_at_utc=utc_now(),
                    http_status=response.status_code,
                    http_content_length=advertised,
                    http_content_encoding=encoding,
                    http_etag=response.headers.get("ETag"),
                    transport_read_completed=True,
                    timestamp_limitation=TIMESTAMP_LIMITATION,
                    response_file=str(response_file), reused_cache=False,
                    **checked,
                )
            atomic_write(response_file, payload)
            write_json(metadata_file, record)
            return frame, record
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            print(f"download_failed month={month} attempt={attempt}/{retries + 1} reason={last_error[:220]}", flush=True)
            if payload is not None:
                failed_name = f"{stem}.failed-attempt{attempt}-{uuid.uuid4().hex[:8]}.rdb"
                atomic_write(responses / failed_name, payload)
            if attempt <= retries:
                time.sleep(min(3 * attempt, 10))
    raise RuntimeError(f"{month}: all {retries + 1} attempts failed: {last_error}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", default="14211010", choices=list(C.STATIONS) + ["03353200"])
    parser.add_argument("--start", default="2021-01-01")
    parser.add_argument("--end", default="2024-12-31")
    parser.add_argument("--run-root", type=Path, default=SUPPORT_ROOT / "runs" / "baseline_14211010_2021-01-01_2024-12-31_e100")
    parser.add_argument("--station-specific-reports", action="store_true", help="Use station-specific report/request/lock files for concurrent stations")
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 5))
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--retries", type=int, default=2, choices=range(0, 6))
    args = parser.parse_args()
    if date.fromisoformat(args.start) > date.fromisoformat(args.end):
        parser.error("--start must not be after --end")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    root = ensure_d_path(args.run_root)
    responses = root / "raw_responses"
    responses.mkdir(parents=True, exist_ok=True)
    months = list(_month_chunks(args.start, args.end))
    station_suffix = f"_{args.station}" if args.station_specific_reports else ""
    report_path = root / f"download_completeness{station_suffix}.json"
    report = {
        "schema_version": SCHEMA_VERSION, "status": "running",
        "source_commit_sha": "a844eeac24de096ee065ec682b517ebb1e2cd82d",
        "helper_file_sha256": file_sha256(Path(__file__)),
        "station": args.station, "start_date": args.start, "end_date": args.end,
        "workers": args.workers, "connect_timeout_seconds": min(30.0, args.timeout),
        "read_timeout_seconds": args.timeout, "retries_after_initial_attempt": args.retries,
        "started_at_utc": utc_now(), "expected_months": len(months),
        "validated_months": 0, "failed_months": [], "monthly_responses": [],
        "all_requested_months_validated": False,
        "completeness_scope": "All requested monthly HTTP/RDB responses validated; this does not assert no measurement gaps.",
        "timestamp_limitation": TIMESTAMP_LIMITATION,
    }
    lock_file = root / f".monthly_download{station_suffix}.lock"
    try:
        lock_handle = os.open(lock_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        print(json.dumps({"status": "blocked", "error": f"Downloader lock already exists: {lock_file}"}), flush=True)
        return 2
    with os.fdopen(lock_handle, "w", encoding="utf-8") as handle:
        json.dump({"pid": os.getpid(), "started_at_utc": utc_now()}, handle)
    try:
        write_json(report_path, report)
        frames = {}
        records = {}
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            jobs = {executor.submit(download_month, args.station, start, end, responses,
                                    args.retries, args.timeout): start for start, end in months}
            for future in as_completed(jobs):
                start = jobs[future]
                try:
                    frame, record = future.result()
                    frames[start] = frame
                    records[start] = record
                except Exception as exc:
                    report["failed_months"].append({"month": start[:7], "error": str(exc)})
                report["validated_months"] = len(frames)
                report["monthly_responses"] = [records[key] for key in sorted(records)]
                report["updated_at_utc"] = utc_now()
                write_json(report_path, report)
        if len(frames) != len(months):
            report["status"] = "incomplete"
            report["completed_at_utc"] = utc_now()
            write_json(report_path, report)
            print(json.dumps({"status": "incomplete", "validated_months": len(frames),
                              "expected_months": len(months), "report": str(report_path)}, ensure_ascii=False), flush=True)
            return 1

        raw = pd.concat([frames[key] for key in sorted(frames)], ignore_index=True)
        tidy = _tidy(raw, args.station)
        missing_features = sorted(set(C.PARAM_ORDER) - set(tidy.columns))
        if missing_features or tidy.empty:
            raise ValueError(f"Combined upstream result is empty or missing features: {missing_features}")
        csv_file = root / "data" / "raw" / f"station_{args.station}.csv"
        csv_file.parent.mkdir(parents=True, exist_ok=True)
        candidate = csv_file.with_name(csv_file.name + ".complete-" + uuid.uuid4().hex + ".csv")
        tidy.to_csv(candidate)
        generated_sha = file_sha256(candidate)
        if csv_file.exists():
            if file_sha256(csv_file) != generated_sha:
                raise FileExistsError(f"Existing CSV differs and was preserved. Complete generated CSV: {candidate}")
            candidate.unlink()
        else:
            # On Windows rename is atomic and fails rather than overwriting an existing destination.
            os.rename(candidate, csv_file)

        expected_grid_rows = ((date.fromisoformat(args.end) - date.fromisoformat(args.start)).days + 1) * 96
        report.update({
            "status": "complete", "all_requested_months_validated": True,
            "completed_at_utc": utc_now(), "raw_response_rows": len(raw),
            "csv_rows": len(tidy), "output_csv": str(csv_file), "csv_sha256": generated_sha,
            "first_local_datetime": str(tidy.index.min()), "last_local_datetime": str(tidy.index.max()),
            "rows_removed_by_upstream_tidy": len(raw) - len(tidy),
            "calendar_15minute_grid_rows": expected_grid_rows,
            "csv_rows_divided_by_calendar_grid_rows": len(tidy) / expected_grid_rows,
            "nonmissing_numeric_values": {name: int(tidy[name].notna().sum()) for name in C.PARAM_ORDER},
            "missing_numeric_values": {name: int(tidy[name].isna().sum()) for name in C.PARAM_ORDER},
        })
        write_json(report_path, report)
        write_json(root / f"download_request{station_suffix}.json", {
            "station": args.station, "start_date": args.start, "end_date": args.end,
            "recorded_at_utc": utc_now(), "raw_sha256": generated_sha,
            "coverage_note": report["completeness_scope"], "completeness_report": str(report_path),
            "all_requested_months_validated": True, "timestamp_limitation": TIMESTAMP_LIMITATION,
        })
        print(json.dumps({"status": "complete", "validated_months": len(frames),
                          "expected_months": len(months), "csv_rows": len(tidy),
                          "csv_sha256": generated_sha, "output_csv": str(csv_file),
                          "report": str(report_path)}, ensure_ascii=False), flush=True)
        return 0
    except Exception as exc:
        report.update(status="failed", completed_at_utc=utc_now(), error=f"{type(exc).__name__}: {exc}")
        write_json(report_path, report)
        print(json.dumps({"status": "failed", "error": report["error"], "report": str(report_path)}, ensure_ascii=False), flush=True)
        return 1
    finally:
        lock_file.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
