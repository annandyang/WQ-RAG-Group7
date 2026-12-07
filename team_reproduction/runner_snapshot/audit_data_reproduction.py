"""Offline verification of the acquired author-ID data; no model training."""
import collections
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent
RUN = ROOT / "runs" / "full_reproduction_20261202"
EVIDENCE = RUN / "audit_evidence"
SOURCE = ROOT / "source" / "WQ-RAG-master"
COMMIT = "a844eeac24de096ee065ec682b517ebb1e2cd82d"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SOURCE))

import numpy as np
import pandas as pd
from wqrag import config as C
from wqrag.data_download import _tidy
from wqrag.preprocessing import (load_raw_station, clean_series, chronological_split,
    fit_standardiser, standardise, make_windows, label_windows)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    assert ROOT.drive.upper() == RUN.drive.upper() == "D:"
    manifest = json.loads((ROOT / "source_tree_manifest.json").read_text(encoding="utf-8"))
    verified_source = 0
    for entry in manifest["entries"]:
        if entry["type"] != "blob":
            continue
        data = (SOURCE / entry["path"]).read_bytes()
        assert hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() == entry["sha"], entry["path"]
        verified_source += 1
    assert verified_source == 61 and manifest["commit_sha"] == COMMIT
    validate = runpy.run_path(str(ROOT / "download_full_data.py"))["validate_rdb"]
    paper1 = pd.read_csv(SOURCE / "paper_results/table1_stations.csv", dtype={"USGS_ID": str})
    paper3 = pd.read_csv(SOURCE / "paper_results/table3_detection_performance.csv", dtype={"station_id": str})
    mapping = json.loads((EVIDENCE / "author_station_mapping.json").read_text(encoding="utf-8"))
    site_records = {item["site_no"]: item for item in mapping["official_site_records"]}
    names = {key: value["station_nm"] for key, value in site_records.items()}
    names["14211010"] = "CLACKAMAS RIVER NEAR OREGON CITY, OR"
    entries = {}
    total_months = 0
    for sid in ("01646500", "03353200", "11447650", "14211010"):
        report_path = RUN / ("download_completeness_" + sid + ".json")
        if not report_path.exists() and sid == "14211010":
            report_path = ROOT / "runs/baseline_14211010_2021-01-01_2024-12-31_e100/download_completeness.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert report["status"] == "complete" and report["validated_months"] == report["expected_months"] == 48
        assert not report["failed_months"] and report["station"] == sid
        frames, patterns = [], collections.Counter()
        for rec in sorted(report["monthly_responses"], key=lambda item: item["start_date"]):
            path = Path(rec["response_file"])
            payload = path.read_bytes()
            meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
            assert sha(payload) == rec["sha256"] == meta["sha256"]
            assert meta["transport_read_completed"] and meta["http_status"] == 200
            frame, checked = validate(payload, sid, rec["start_date"], rec["end_date"])
            assert checked["bytes"] == meta["bytes"] and checked["rows"] == meta["rows"]
            patterns[tuple(sum(col.endswith("_" + code) for col in frame.columns) for code in C.PARAMETERS)] += 1
            frames.append(frame)
            total_months += 1
        raw = pd.concat(frames, ignore_index=True)
        rebuilt = _tidy(raw, sid)
        raw_path = RUN / "data/raw" / ("station_" + sid + ".csv")
        actual_payload = raw_path.read_bytes()
        assert sha(actual_payload) == report["csv_sha256"]
        assert sha(rebuilt.to_csv().encode("utf-8")) == sha(actual_payload), "CSV differs from original _tidy reconstruction"
        assert len(raw) == report["raw_response_rows"] and len(rebuilt) == report["csv_rows"]
        selected = {name: next(col for col in raw.columns if col.endswith("_" + code))
                    for code, name in C.PARAMETERS.items()}
        alternatives = {name: [col for col in raw.columns if col.endswith("_" + code) and col != selected[name]]
                        for code, name in C.PARAMETERS.items()}
        data = load_raw_station(sid, RUN / "data/raw")
        clean = clean_series(data)
        parts = dict(zip(("train", "val", "test"), chronological_split(clean)))
        mean, std = fit_standardiser(parts["train"])
        counts, positives, parameter_positives, date_ranges, discontinuous = {}, {}, {}, {}, {}
        for label, series in parts.items():
            windows = make_windows(standardise(series, mean, std))
            labels = label_windows(windows)
            counts[label], positives[label] = len(windows), int(labels.sum())
            parameter_positives[label] = {name: int((np.abs(windows[:, :, j]).max(axis=1) > C.LABEL_SIGMA).sum())
                                         for j, name in enumerate(C.PARAM_ORDER)}
            date_ranges[label] = [str(series.index.min()), str(series.index.max())]
            # pandas may store DatetimeIndex integers in microseconds; compare explicit ns.
            timestamp_ns = series.index.to_numpy(dtype="datetime64[ns]").astype(np.int64)
            bad_edges = np.diff(timestamp_ns) != C.SAMPLING_MINUTES * 60 * 10**9
            prefix = np.r_[0, np.cumsum(bad_edges)]
            starts = C.WINDOW_STRIDE * np.arange(len(windows))
            discontinuous[label] = int(((prefix[starts + C.WINDOW_SIZE - 1] - prefix[starts]) > 0).sum())
        paper_id = "03351000" if sid == "03353200" else sid
        row = paper1[paper1["USGS_ID"] == paper_id].iloc[0]
        reference = paper3[(paper3["station_id"] == paper_id) & (paper3["Model"] == "PatchTST")].iloc[0]
        paper_n = int(sum(reference[key] for key in ("TP", "FP", "FN", "TN")))
        paper_positive = int(reference["TP"] + reference["FN"])
        whole = make_windows(standardise(clean, mean, std))
        nt, nv = int(len(whole) * C.TRAIN_RATIO), int(len(whole) * C.VAL_RATIO)
        entries[sid] = {
            "actual_station_name": names[sid], "official_metadata": site_records.get(sid),
            "paper_reference_station_id": paper_id,
            "mapping_basis": "Supplement S1.2 explicitly uses03353200; actual USGS name is Eagle Creek" if sid == "03353200" else "literal printed paper station ID",
            "download_complete_months": 48, "monthly_sha_bytes_rows_revalidated": True,
            "source_report": str(report_path), "raw_csv": str(raw_path), "csv_sha256": sha(actual_payload),
            "raw_response_rows": len(raw), "csv_rows_after_original_tidy": len(rebuilt),
            "rows_removed_by_original_tidy": len(raw) - len(rebuilt),
            "paper_table1_raw_rows": int(row["Raw_Rows"]), "paper_table1_clean_rows": str(row["Clean_Rows"]),
            "response_rows_equal_paper_raw": len(raw) == int(row["Raw_Rows"]),
            "csv_rows_equal_paper_raw": len(rebuilt) == int(row["Raw_Rows"]),
            "five_parameters_present_and_nonempty": all(rebuilt[name].notna().any() for name in C.PARAM_ORDER),
            "missing_numeric_values": {name: int(rebuilt[name].isna().sum()) for name in C.PARAM_ORDER},
            "parameter_series_column_count_patterns": [{"counts_in_parameter_order": list(key), "months": value} for key, value in patterns.items()],
            "original_tidy_selected_series": selected, "ignored_alternative_series": alternatives,
            "clean_rows": len(clean), "clean_date_range": [str(clean.index.min()), str(clean.index.max())],
            "window_counts": counts, "positive_window_counts": positives,
            "parameter_positive_window_counts": parameter_positives,
            "split_date_ranges": date_ranges, "windows_crossing_non15min_gaps": discontinuous,
            "training_mean": mean.tolist(), "training_std": std.tolist(),
            "paper_table3_test_windows": paper_n, "paper_table3_positive_windows": paper_positive,
            "test_label_counts_not_aligned_with_paper": counts["test"] != paper_n or positives["test"] != paper_positive,
            "window_before_split_diagnostic_only": {"window_counts": [nt, nv, len(whole)-nt-nv],
                "test_positive_count_with_current_statistics_and_sigma": int(label_windows(whole[nt+nv:]).sum()),
                "used_to_change_pipeline": False},
        }
    supplement_checks = {
        "source_docx": str(EVIDENCE / "supplement_mmc1_docx.docx"),
        "source_url": "https://ars.els-cdn.com/content/image/1-s2.0-S0301479726022139-mmc1.docx",
        "sha256": "5d0b313f8634aea3a626e5d0d57f5df27e471900879436d5802507a7f8b43624",
        "read_only_render_pdf": str(EVIDENCE / "supplement_mmc1_rendered.pdf"),
        "station_heading_render_page": 5, "numeric_tables_visually_checked_pages": [6,8],
        "Clackamas_Temperature_C_examples": [{"table":"S7","value":29.33,"z":4.11},{"table":"S8","value":25.773,"z":4.27}],
        "temperature_z_monotonicity_consistent_with_one_fixed_positive_std": False,
        "White_DO_example": {"table":"S5","value_mgL":32.897,"declared_preprocess_upper_bound_mgL":25},
        "limits": "These inconsistencies do not identify the exact original window-label array or its479 positives."
    }
    audit = {
        "schema_version": 1, "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_root": str(RUN), "source_commit_sha": COMMIT, "source_blobs_reverified": verified_source,
        "scope": "Acquisition and unchanged upstream preprocessing audit; no training or innovation changes",
        "validated_monthly_responses": total_months, "stations": entries,
        "station_identity_mapping": mapping,
        "github_history_audit": str(EVIDENCE / "github_history_audit.json"),
        "supplementary_material_checks": supplement_checks,
        "timestamp_limitation": "Original _tidy ignores tz_cd and deduplicates naive local wall time. CSV timestamps are not UTC.",
        "remaining_blockers": [
            {"id":"printed_white_id_no_requested_data","detail":"03351000 full2021-2024 five-parameter request returns no matching sites/series; zero valid observation rows. Four-site work uses explicit author-supplement03353200 mapping, not literal-ID equivalence."},
            {"id":"published_window_truth_not_recovered","detail":"Original per-window labels, split indices and normalization statistics were not found in the public3-commit history or downloaded supplement. Preserve all reported label-count differences; do not tune to published counts."},
            {"id":"supplement_named_outputs_not_in_repository","detail":"Supplement S4 names per-anomaly/runtime CSVs, but these files are absent from the visible initial/current trees and no releases are available."},
        ],
        "known_original_implementation_limits": [
            "Training does not filter out positive-labelled train windows despite paper normal-only wording.",
            "Long-gap row dropping can make96-sample windows cross elapsed-time gaps.",
            "For multiple time series per parameter, original _tidy retains the first column rather than coalescing alternatives."
        ],
        "causal_ground_truth_available": False,
    }
    correction_path = RUN / "provenance/data_audit_datetime_unit_correction.json"
    independent_path = RUN / "provenance/test_window_timestamp_continuity_audit.json"
    if correction_path.exists():
        correction = json.loads(correction_path.read_text(encoding="utf-8-sig"))
        independent = json.loads(independent_path.read_text(encoding="utf-8-sig"))
        assert sha(independent_path.read_bytes()) == correction["independent_npz_audit_sha256"]
        for rec in independent["stations"]:
            sid = rec["station_id"]
            assert entries[sid]["windows_crossing_non15min_gaps"]["test"] == rec["windows_crossing_non_15_minute_interval"]
            entries[sid]["test_gap_count_matches_independent_npz_audit"] = True
        audit["schema_version"] = 2
        audit["gap_count_correction"] = {
            "correction_record": str(correction_path), "correction_record_sha256": sha(correction_path.read_bytes()),
            "previous_incorrect_counts": correction["previous_incorrect_windows_crossing_non15min_gaps"],
            "previous_error": correction["cause"], "old_count_field_superseded": True,
            "timestamp_integer_unit_after_explicit_cast": "ns",
            "independent_npz_audit": str(independent_path), "independent_npz_audit_sha256": sha(independent_path.read_bytes()),
            "all_four_test_gap_counts_match_independent_npz": True,
            "source_data_models_KB_unchanged": True}
    eagle_audit = ROOT / "EAGLE_TIMESERIES_AUDIT.json"
    if eagle_audit.exists():
        audit["eagle_timeseries_audit"] = str(eagle_audit)
    dump(ROOT / "DATA_REPRODUCTION_AUDIT.json", audit)
    lines = ["# 四站数据复现审计", "", "记录日期：2026年12月2日。本站点数据获取和离线核验已经完成；模型训练、解释生成与最终指标由主执行流程另行记录。", "",
             "## 数据身份与复现范围", "",
             "论文正文和 Table 1 使用03351000，但官方目录将其识别为 White River near Nora。对该站2021–2024年和五个水质代码的完整请求返回“No sites found matching all criteria”，有效观测行为0。", "",
             "补充材料 S1.2 明确写 USGS-03353200，官方名称为 Eagle Creek at Zionsville, IN，坐标39.94642217、-86.260249（NWIS元数据NAD83）。其月响应合计139584行，与论文White行的Raw Rows一致。这为“按作者补充材料站号重建”提供直接证据，但不能把Eagle Creek改称为Nora站。", "",
             "结果应保留两个视图：正文印刷站号中可运行的三站01646500/11447650/14211010；依据补充材料站号重建的四站01646500/03353200/11447650/14211010。后者对03353200的名称应明确标注Eagle Creek及作者原称White的映射。", "",
             "## 实际数据与未修改的预处理结果", ""]
    for sid, value in entries.items():
        wc, pc = value["window_counts"], value["positive_window_counts"]
        lines += [f"### {sid} — {value['actual_station_name']}", "",
            f"- 月响应48/48通过；SHA/字节/行数全部复核。响应层{value['raw_response_rows']}行；原始_tidy后CSV为{value['csv_rows_after_original_tidy']}行，移除{value['rows_removed_by_original_tidy']}个重复本地时间戳。",
            f"- 论文Raw Rows为{value['paper_table1_raw_rows']}。响应层是否相等：{value['response_rows_equal_paper_raw']}；CSV层是否相等：{value['csv_rows_equal_paper_raw']}。两种口径分别保留，未补造行以匹配论文。",
            f"- 清洗后{value['clean_rows']}行；训练/验证/测试窗口{wc['train']}/{wc['val']}/{wc['test']}；对应3σ正类{pc['train']}/{pc['val']}/{pc['test']}。",
            f"- 论文对照测试窗口/正类为{value['paper_table3_test_windows']}/{value['paper_table3_positive_windows']}；本次为{wc['test']}/{pc['test']}。标签不一致时不作性能提升解释。",
            f"- 显式按纳秒统一后的跨非15分钟间隔窗口：训练/验证/测试{value['windows_crossing_non15min_gaps']['train']}/{value['windows_crossing_non15min_gaps']['val']}/{value['windows_crossing_non15min_gaps']['test']}；窗口数组和标签未修改。",
            f"- [原始CSV]({Path(value['raw_csv']).as_posix()})；[逐月完整性报告]({Path(value['source_report']).as_posix()})。", ""]
    if correction_path.exists():
        lines += ["## 审计计数更正", "",
            "旧版跨缺口计数因 pandas DatetimeIndex 的微秒整数与纳秒常量混用，误将所有窗口计为跨缺口。现已显式转为 datetime64[ns] 后重算，四站测试计数与独立 NPZ 审计一致。旧 JSON、报告、helper 和 SHA 均已归档，错误字段保留在更正记录；原始数据、预处理数组、标签、模型和知识库均未修改。", "",
            f"[旧版归档及更正记录]({correction_path.as_posix()})；[独立 NPZ 时间连续性审计]({independent_path.as_posix()})。", ""]
    lines += ["## 时间与多时间序列口径", "",
        "原始_tidy忽略tz_cd，保留本地墙钟并删除重复值；CSV不能直接标为UTC。本次所有月份RDB均保留。每参数的候选列、实际选中的第一列、被忽略的替代列以及缺失值计数均写入JSON。遇到多个序列仍执行原始规则，没有私自合并列来改变结果。长缺口删除后的窗口跨时审计同样保留。", "",
        "## 历史代码和标签差异", "",
        "公开master只有三个提交；最早799df9eb至当前a844eeac间运行代码未变，只有README及PAPER_ALIGNMENT文档变化。最早配置已经使用03351000，并注释旧代码曾用03353200；可访问历史没有保留那份旧实现、原始逐窗口标签或归一化统计量。补充材料S4列出的逐异常CSV也不在可访问目录树或发布版本中。", "",
        "补充材料已下载并以只读方式渲染。第5页确认03353200标题；第6页Table S5含DO=32.897 mg/L，高于论文所述25 mg/L物理过滤上限；第8页Table S7/S8温度29.33对应z=4.11，而较低温度25.773却对应更高z=4.27，不能同时来自同一固定均值和正标准差。这里只报告数值一致性问题，不能据此推断原始479个标签的确切生成方法。", "",
        "Clackamas的只读切分顺序核算可得到4074/873/874窗口，但保留当前统计量及3σ规则后测试正类仍为27。该核算没有用于修改流水线或拟合论文计数。", "",
        "## 尚未消除的限制", "",
        "正文03351000的五参数数据不可获得；完整四站视图必须披露作者补充材料ID映射。原始论文逐窗口真值、分割索引和实验版本未恢复，因此标签差异仍应与所有模型分数一起披露。统计3σ标签不等于污染事件或根因真值；本次没有独立因果真值。", "",
        f"[完整机器可读审计]({(ROOT/'DATA_REPRODUCTION_AUDIT.json').as_posix()})；[作者站号映射]({(EVIDENCE/'author_station_mapping.json').as_posix()})；[历史核验]({(EVIDENCE/'github_history_audit.json').as_posix()})；[补充材料原件]({(EVIDENCE/'supplement_mmc1_docx.docx').as_posix()})；[只读渲染]({(EVIDENCE/'supplement_mmc1_rendered.pdf').as_posix()})。", ""]
    (ROOT / "DATA_REPRODUCTION_AUDIT.zh-CN.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"status":"verified","monthly_responses":total_months,"source_blobs":verified_source,
        "stations":{sid:{"response_rows":v["raw_response_rows"],"csv_rows":v["csv_rows_after_original_tidy"],"clean_rows":v["clean_rows"],"windows":v["window_counts"],"positives":v["positive_window_counts"]} for sid,v in entries.items()},
        "audit_json":str(ROOT/"DATA_REPRODUCTION_AUDIT.json"),"report":str(ROOT/"DATA_REPRODUCTION_AUDIT.zh-CN.md")},ensure_ascii=False))


if __name__ == "__main__":
    main()
