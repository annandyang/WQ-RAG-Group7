"""Read the team's frozen original outputs without retraining or rebuilding Chroma.
Only load trusted local NPZ files. Author imports are resolved from --repo."""
import argparse, os, sys, shutil, tempfile
from pathlib import Path
from .common import STATIONS, EXPECTED, PARAMS, load, dump, new_dir, file_sha, tree_sha, sha, write_csv
from .grouping import construct_groups, matches_proposal
from .facts import select_rules, validate_case, validate_catalog

def author_repo(repo):
    repo=Path(repo).resolve()
    if not (repo/"wqrag/explainer.py").is_file(): raise ValueError("Pass the actual author/team repository root")
    sys.path.insert(0,str(repo))
    return repo

def path_for(processed,sid):
    xs=[p for p in Path(processed).glob("*.npz") if sid in p.name]
    if len(xs)!=1: raise ValueError(f"{sid}: need exactly one processed StationData NPZ; found {xs}")
    return xs[0]

def seen_inventory(results,out):
    items=[]
    for f in sorted((Path(results)/"explanations").glob("*.json")):
        obj=load(f)
        vals=obj if isinstance(obj,list) else [x for v in obj.values() if isinstance(v,list) for x in v] if isinstance(obj,dict) else []
        for x in vals:
            if isinstance(x,dict) and "window_index" in x and "station_id" in x:
                items.append({"station_id":str(x["station_id"]).removeprefix("USGS-"),"window_index":x["window_index"],"timestamp":x.get("timestamp"),"file":f.name,"rank":x.get("rank"),"seen_by_team":""})
    write_csv(out,items,["station_id","window_index","timestamp","file","rank","seen_by_team"])

def export(repo,processed,results,seen_path,out):
    import numpy as np
    repo=author_repo(repo)
    from wqrag.preprocessing import StationData
    from wqrag.explainer import extract_anomalies, FULL_PROMPT
    from wqrag import config as C
    if C.WINDOW_SIZE!=96 or C.WINDOW_STRIDE!=24:raise ValueError("Unexpected source window settings")
    seen_obj=load(seen_path)
    if seen_obj.get("complete") is not True:raise ValueError("Review all previously used examples and confirm complete=true")
    seen={(str(x["station_id"]).removeprefix("USGS-"),int(x["window_index"])) for x in seen_obj["windows"]}
    if ("01646500",265) not in seen or not any(s=="14211010" for s,i in seen):
        raise ValueError("Known Potomac 265 and previously discussed Clackamas windows required")
    out=new_dir(out); windows=[]; candidates={}; sources={}
    for sid in STATIONS:
        npz=path_for(processed,sid); r=Path(results)
        sc=r/f"scores_{sid}.npz"; dt=r/f"detection_{sid}.json"; wt=r/"models"/f"PatchTST_{sid}.pt"
        if not wt.is_file():raise ValueError(f"Frozen PatchTST weight missing: {wt}")
        sd=StationData.load(npz)
        if str(sd.station_id)!=sid or set(sd.columns)!=set(PARAMS):raise ValueError("Wrong station/features")
        with np.load(sc,allow_pickle=False) as z:
            scores=z["PatchTST_test"].copy()
            if "labels" in z and not np.array_equal(z["labels"],sd.test_labels):raise ValueError("Frozen score label mismatch")
            threshold=float(load(dt)["models"]["PatchTST"]["threshold"])
            if "PatchTST_pred" in z and not np.array_equal(scores>threshold,z["PatchTST_pred"].astype(bool)):raise ValueError("Threshold/prediction mismatch")
        if scores.shape!=(len(sd.test),) or not np.isfinite(scores).all() or not np.isfinite(threshold):raise ValueError("Invalid saved scores")
        aa=extract_anomalies(sd,scores,threshold,top_n=len(scores),detector="PatchTST")
        if set(a["window_index"] for a in aa)!=set(np.where(scores>threshold)[0].tolist()):raise ValueError("Not all alerts exported")
        for a in aa:
            i=int(a["window_index"]); start=i*24
            times=[str(t) for t in sd.test_index[start:start+96]]
            if len(times)!=96 or not np.allclose(sd.test_series[start:start+96],sd.test[i],rtol=0,atol=1e-7):raise ValueError(f"{sid}/{i}: source-to-window alignment mismatch")
            if str(sd.test_index[start+int(a["peak_step"])])!=a["timestamp"]:raise ValueError("Peak timestamp mismatch")
            windows.append({"station_id":sid,"window_index":i,"score":float(scores[i]),"times":times})
            obs=[{"parameter":k,"unit":PARAMS[k],"value":float(a["parameters"][k]),"z":float(a["deviations"][k]),
                  "mean":float(sd.mean[j]),"std":float(sd.std[j])} for j,k in enumerate(sd.columns)]
            candidates[f"{sid}:{i}"]={"station_id":sid,"station_name":sd.name,"timestamp":a["timestamp"],
                "window_index":i,"peak_step":int(a["peak_step"]),"query":a["retrieval_query"],"observations":obs,
                "detector":{"score":float(a["reconstruction_error"]),"threshold":float(a["threshold"]),"severity":float(a["severity_score"])}}
        sources[sid]={f.name:file_sha(f) for f in (npz,sc,dt,wt)}
    dump(out/"all_alert_windows.json",windows)
    groups,audit,summary=construct_groups(windows,seen)
    dump(out/"manifest.DRAFT.json",groups); dump(out/"seen.json",seen_obj)
    write_csv(out/"continuity.csv",audit,list(audit[0]))
    write_csv(out/"counts.csv",summary,list(summary[0]))
    reps={g["group_id"]:dict(candidates[f"{g['station_id']}:{g['representative']}"],case_id=g["group_id"],split=g["split"],kind="real",evidence=[],rules=[]) for g in groups}
    for c in reps.values():validate_case(c)
    dump(out/"representatives.DRAFT.json",list(reps.values()))
    dump(out/"provenance.json",{"sources":sources,"source_code":{n:file_sha(repo/"wqrag"/n) for n in ("config.py","explainer.py","preprocessing.py","knowledge_base.py")},
                                "manifest_sha":sha(groups),"representatives_sha":sha(list(reps.values())),"counts_match":matches_proposal(summary)})
    (out/"author_prompt.txt").write_text(FULL_PROMPT,encoding="utf-8")
    print(summary)
    if not matches_proposal(summary):raise ValueError("Counts differ from proposal. Files kept for audit; revise protocol before formal run.")
    print("Draft split complete; inspect seen membership and confirm before retrieval.")

def retrieve(repo,export_dir,kb_index,out):
    """Read from a temporary independent copy, NEVER call build_vector_store auto-rebuild."""
    repo=author_repo(repo)
    from wqrag import config as C
    from wqrag.knowledge_base import embedding_model,make_retriever
    from langchain_chroma import Chroma
    p=Path(export_dir); q=Path(kb_index).resolve()
    prov=load(p/"provenance.json"); groups=load(p/"manifest.DRAFT.json")
    if any(file_sha(repo/"wqrag"/n)!=h for n,h in prov["source_code"].items()):raise ValueError("Author source changed since export")
    if not prov["counts_match"] or sha(groups)!=prov["manifest_sha"]:raise ValueError("Group draft mismatch")
    if not (q/"chroma.sqlite3").is_file():raise ValueError("Missing frozen Chroma index; no rebuild allowed")
    if (C.RETRIEVER_K,C.RETRIEVER_FETCH_K,C.RETRIEVER_LAMBDA)!=(6,20,.7):raise ValueError("Retriever differs from frozen proposal")
    out=new_dir(out); raw=load(p/"representatives.DRAFT.json")
    if sha(raw)!=prov["representatives_sha"]:raise ValueError("Representative facts changed since export")
    hash_before=tree_sha(q)
    # An independent copy on the output drive avoids touching the frozen source.
    copy=out/"_working_chroma"; shutil.copytree(q,copy)
    if tree_sha(copy)!=hash_before:raise ValueError("Index changed while copying; close other writers")
    vs=Chroma(persist_directory=str(copy),collection_name=C.CHROMA_COLLECTION,
              embedding_function=embedding_model(),collection_metadata={"hnsw:space":"cosine"})
    n=vs._collection.count()
    if n!=6450:raise ValueError(f"Expected frozen 6450 chunks, got {n}; document difference before running")
    retriever=make_retriever(vs)
    for c in raw:
        docs=retriever.invoke(c["query"])
        if len(docs)!=6:raise ValueError(f"{c['case_id']}: expected 6 chunks")
        for rank,d in enumerate(docs,1):
            md={str(k):str(v) for k,v in d.metadata.items()}
            source=md.get("source")
            if not source or source=="?":raise ValueError("Unlocatable source")
            chunk=sha({"metadata":md,"text":d.page_content})[:24]
            c["evidence"].append({"source_id":source,"chunk_id":chunk,"text":d.page_content,"metadata":md,"rank":rank})
        validate_case(c)
    del retriever,vs
    if tree_sha(q)!=hash_before:raise ValueError("Frozen index changed during retrieval")
    for split in ("dev","test"):
        dump(out/f"{split}.evidence.json",[c for c in raw if c["split"]==split])
    dump(out/"retrieval_provenance.json",{"original_index_sha":hash_before,"chunks":6450,"embedding":C.EMBEDDING_MODEL,
        "collection":C.CHROMA_COLLECTION,"k":6,"fetch_k":20,"lambda":.7,"group_sha":sha(groups),"input_provenance":prov,
        "dev_sha":sha([c for c in raw if c["split"]=="dev"]),"test_sha":sha([c for c in raw if c["split"]=="test"])})
    shutil.copy2(p/"author_prompt.txt",out/"author_prompt.txt")
    print("Fixed evidence for both splits saved. Do not view test outputs until protocol freeze.")
