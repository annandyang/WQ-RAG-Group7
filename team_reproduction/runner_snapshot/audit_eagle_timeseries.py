"""Read-only Eagle Creek time-series coverage diagnosis; variants stay in memory."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
RUN = ROOT / "runs/full_reproduction_20261202"
SOURCE = ROOT / "source/WQ-RAG-master"
sys.path.insert(0, str(SOURCE))
import numpy as np
import pandas as pd
from wqrag import config as C
from wqrag.data_download import _parse_rdb, _tidy
from wqrag.preprocessing import (clean_series, chronological_split, fit_standardiser,
    standardise, make_windows, label_windows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def summary(df):
    clean = clean_series(df)
    tr, va, te = chronological_split(clean)
    mean, std = fit_standardiser(tr)
    counts, positives = {}, {}
    for name, part in zip(("train","val","test"),(tr,va,te)):
        windows = make_windows(standardise(part, mean, std))
        counts[name], positives[name] = len(windows), int(label_windows(windows).sum())
    return {"clean_rows":len(clean), "clean_date_range":[str(clean.index.min()),str(clean.index.max())],
        "window_counts":counts, "positive_window_counts":positives,
        "split_date_ranges":{name:[str(part.index.min()),str(part.index.max())]
                            for name,part in zip(("train","val","test"),(tr,va,te))},
        "training_mean":mean.tolist(),"training_std":std.tolist()}


def stage_audit(df):
    sentinel = df.replace(C.USGS_SENTINEL, np.nan)
    bounded = sentinel.copy()
    violations = {}
    for name,(lo,hi) in C.PHYSICAL_BOUNDS.items():
        bad = (bounded[name] < lo) | (bounded[name] > hi)
        violations[name] = int(bad.sum())
        bounded.loc[bad,name] = np.nan
    bounded = bounded[~bounded.index.duplicated(keep="first")].sort_index()
    grid = bounded.asfreq(str(C.SAMPLING_MINUTES)+"min")
    filled = grid.ffill(limit=C.MAX_GAP_STEPS)
    source_clean = clean_series(df)
    pd.testing.assert_frame_equal(filled.dropna(how="any"),source_clean)
    nan_only_grid = sentinel[~sentinel.index.duplicated(keep="first")].sort_index().asfreq(str(C.SAMPLING_MINUTES)+"min")
    nan_only_clean = nan_only_grid.ffill(limit=C.MAX_GAP_STEPS).dropna(how="any")
    return {"input_rows":len(df),"input_missing_by_parameter":{name:int(df[name].isna().sum()) for name in C.PARAM_ORDER},
        "sentinel_values_by_parameter":{name:int((df[name]==C.USGS_SENTINEL).sum()) for name in C.PARAM_ORDER},
        "out_of_original_physical_bounds_after_sentinel_removal":violations,
        "regular_15minute_grid_rows":len(grid),
        "missing_grid_values_before_ffill":{name:int(grid[name].isna().sum()) for name in C.PARAM_ORDER},
        "missing_grid_values_after_ffill":{name:int(filled[name].isna().sum()) for name in C.PARAM_ORDER},
        "rows_with_any_missing_before_ffill":int(grid.isna().any(axis=1).sum()),
        "rows_excluded_after_original_ffill":int(filled.isna().any(axis=1).sum()),
        "original_clean_rows":len(source_clean),
        "counterfactual_nan_handling_without_physical_bounds_clean_rows":len(nan_only_clean),
        "extra_clean_row_loss_due_to_original_physical_bounds":len(nan_only_clean)-len(source_clean)}


def main():
    assert ROOT.drive.upper() == RUN.drive.upper() == "D:"
    path = RUN/"data/raw/station_03353200.csv"
    csv_before = sha(path)
    report = json.loads((RUN/"download_completeness_03353200.json").read_text(encoding="utf-8"))
    frames, monthly, comments = [],[],{}
    for rec in sorted(report["monthly_responses"],key=lambda v:v["start_date"]):
        text = Path(rec["response_file"]).read_text(encoding="utf-8")
        frame = _parse_rdb(text)
        frame["_audit_month"] = rec["month"]
        frames.append(frame)
        counts = {code:sum(col.endswith("_"+code) for col in frame.columns) for code in C.PARAMETERS}
        monthly.append({"month":rec["month"],"matching_series_column_counts":counts,
            "numeric_nonmissing_by_column":{col:int(pd.to_numeric(frame[col],errors="coerce").notna().sum())
                for col in frame.columns if any(col.endswith("_"+code) for code in C.PARAMETERS)}})
        for col in frame.columns:
            if any(col.endswith("_"+code) for code in C.PARAMETERS) and col not in comments:
                tsid=col.split("_")[0]
                comments[col]=[line for line in text.splitlines() if line.startswith("#") and tsid in line][:4]
    raw = pd.concat(frames,ignore_index=True).drop(columns="_audit_month")
    timestamp = pd.to_datetime(raw["datetime"],errors="coerce")
    original = _tidy(raw,"03353200")[C.PARAM_ORDER]
    alt = pd.DataFrame(index=timestamp)
    coverage={}
    for code,name in C.PARAMETERS.items():
        cols=[col for col in raw.columns if col.endswith("_"+code)]
        numeric=raw[cols].apply(pd.to_numeric,errors="coerce")
        first=numeric.iloc[:,0]
        other=numeric.iloc[:,1:]
        lo,hi=C.PHYSICAL_BOUNDS[name]
        alt[name]=numeric.bfill(axis=1).iloc[:,0].to_numpy()
        individual=[]
        for col in cols:
            valid=numeric[col].notna()
            plausible=numeric[col].between(lo,hi)
            individual.append({"column":col,"numeric_nonmissing_rows_in_raw_responses":int(valid.sum()),
                "physically_plausible_rows":int(plausible.sum()),
                "first_numeric_datetime":str(timestamp[valid].min()),"last_numeric_datetime":str(timestamp[valid].max()),
                "numeric_rows_by_year":{str(year):int((valid & timestamp.dt.year.eq(year)).sum()) for year in range(2021,2025)},
                "original_RDB_description_lines":comments.get(col,[])})
        other_nonmissing=other.notna().any(axis=1) if len(cols)>1 else pd.Series(False,index=raw.index)
        other_plausible=other.apply(lambda s:s.between(lo,hi)).any(axis=1) if len(cols)>1 else pd.Series(False,index=raw.index)
        coverage[name]={"parameter_code":code,"column_count":len(cols),"original_first_column":cols[0],
            "candidate_series":individual,
            "first_missing_with_other_numeric_available_raw_rows":int((first.isna() & other_nonmissing).sum()),
            "first_out_of_bounds_with_other_plausible_raw_rows":int((first.notna() & ~first.between(lo,hi) & other_plausible).sum())}
    alt.index.name="datetime"
    alt=alt[~alt.index.isna()].sort_index()
    alt=alt[~alt.index.duplicated(keep="first")]
    original_stats=summary(original)
    alternate_stats=summary(alt)
    assert len(original)==139568 and original_stats["clean_rows"]==79431
    assert csv_before==sha(path)
    result={"schema_version":1,"recorded_at_utc":datetime.now(timezone.utc).isoformat(),"station_id":"03353200",
        "actual_station_name":"EAGLE CREEK AT ZIONSVILLE, IN","author_supplement_reference":"S1.2 calls03353200 White River",
        "scope":"Read-only data diagnosis; original central CSV,NPZ and upstream source are not modified.",
        "raw_response_rows":len(raw),"unique_local_timestamp_rows":len(original),"per_parameter_series_coverage":coverage,
        "monthly_series_coverage":monthly,
        "original_first_series_pipeline":{"stages":stage_audit(original),"preprocessing":original_stats},
        "audit_only_first_numeric_nonmissing_coalescing":{
            "rule":"For each raw observation and parameter, retain the first numeric nonmissing candidate in original column order; then use original deduplication,physical bounds,ffill,split,training-stat standardizer,window and3sigma rules.",
            "no_parameter_search_or_target_count_fitting":True,
            "stages":stage_audit(alt),"preprocessing":alternate_stats,"used_for_training":False,
            "written_as_dataset":False},
        "paper_reference":{"printed_station_id":"03351000","supplement_station_id":"03353200",
            "raw_rows":139584,"clean_rows":114702,"test_windows":356,"test_positive_windows":217},
        "comparison_to_paper":{"original_clean_matches":original_stats["clean_rows"]==114702,
            "coalesced_clean_matches":alternate_stats["clean_rows"]==114702,
            "coalesced_test_N_matches":alternate_stats["window_counts"]["test"]==356,
            "coalesced_test_positive_count_matches":alternate_stats["positive_window_counts"]["test"]==217,
            "exact_published_window_labels_or_author_statistics_recovered":False},
        "preservation":{"central_csv_sha256_before":csv_before,"central_csv_sha256_after":sha(path),
            "central_csv_unchanged":True,"npz_written_by_audit":False,"upstream_source_written_by_audit":False},
        "interpretation_limit":"Coverage can explain losses caused by choosing one series. Matching a count alone would not establish original paper split indices,normalization statistics or label identities."}
    dump(ROOT/"EAGLE_TIMESERIES_AUDIT.json",result)
    data_path=ROOT/"DATA_REPRODUCTION_AUDIT.json"
    audit=json.loads(data_path.read_text(encoding="utf-8"))
    audit["eagle_timeseries_audit"]=str(ROOT/"EAGLE_TIMESERIES_AUDIT.json")
    dump(data_path,audit)
    report_path=ROOT/"DATA_REPRODUCTION_AUDIT.zh-CN.md"
    text=report_path.read_text(encoding="utf-8")
    extra=["","## Eagle Creek 多时间序列诊断（只读）","",
        "按月读取48份缓存后，候选时间序列及其逐年覆盖、首末有效时间和补充缺测能力均已落盘。原始代码仍选择每参数第一列；这里只在内存中额外计算一次按原始列顺序取第一个非缺测数值的对照。",
        f"原始第一列规则清洗后{original_stats['clean_rows']}行；只读合并对照清洗后{alternate_stats['clean_rows']}行。合并对照仍使用不变的物理边界、补齐规则、70/15/15切分、训练集均值标准差、96/24窗口和3σ标签，训练/验证/测试窗口为{alternate_stats['window_counts']['train']}/{alternate_stats['window_counts']['val']}/{alternate_stats['window_counts']['test']}，正类为{alternate_stats['positive_window_counts']['train']}/{alternate_stats['positive_window_counts']['val']}/{alternate_stats['positive_window_counts']['test']}。",
        "该对照没有写成训练CSV或NPZ，没有用于任何模型训练，也没有寻找能匹配论文计数的参数。原始训练输入的哈希保持不变；即使某个计数接近论文，也不能代替作者原始标签和统计量。",
        f"[逐序列覆盖与清洗阶段审计]({(ROOT/'EAGLE_TIMESERIES_AUDIT.json').as_posix()})。",""]
    report_path.write_text(text+"\n".join(extra),encoding="utf-8")
    print(json.dumps({"status":"audited","series_counts":{name:value["column_count"] for name,value in coverage.items()},
        "first_missing_complemented":{name:value["first_missing_with_other_numeric_available_raw_rows"] for name,value in coverage.items()},
        "original":original_stats,"coalesced_audit_only":alternate_stats,
        "original_stages":result["original_first_series_pipeline"]["stages"],
        "coalesced_stages":result["audit_only_first_numeric_nonmissing_coalescing"]["stages"],
        "comparison":result["comparison_to_paper"],"csv_unchanged":True},ensure_ascii=False))


if __name__=="__main__":
    main()
