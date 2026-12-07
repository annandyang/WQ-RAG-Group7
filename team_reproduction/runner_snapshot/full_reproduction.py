"""Run original WQ-RAG experiments with checkpoints and honest availability counts."""
from __future__ import annotations
import argparse, hashlib, json, os, sys, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
TRACE_LOCK=threading.Lock()
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'source'/'WQ-RAG-master'
sys.path.insert(0,str(SOURCE))
from wqrag import config as C
from wqrag.utils import load_json, save_json
from wqrag.preprocessing import prepare_all, station_table
PRINTED_PAPER_SITES=('01646500','03351000','11447650','14211010')
PAPER_SITES=('01646500','03353200','11447650','14211010')
C.STATIONS['03353200']={**C.STATIONS['03351000'],'name':'Eagle Creek at Zionsville, IN (author supplement calls White River)','short':'Eagle Creek','label':'Eagle Creek (author White)','lat':39.94642217,'lon':-86.260249} 
C.STATIONS.pop('03351000',None)
C.STATION_ORDER=list(PAPER_SITES)
RUN=Path(C.PROJECT_ROOT).resolve()
if RUN.drive.upper()!='D:': raise RuntimeError('All outputs must stay on D:')
# Chroma Windows HNSW persistence fails for non-ASCII paths (local paired probe).
# Only the index location changes; source, documents, embeddings and retrieval stay fixed.
C.CHROMA_DB_DIR=Path('D:/WQRAG_Runtime/chroma')/hashlib.sha256(str(RUN).encode('utf8')).hexdigest()[:16]
C.CHROMA_DB_DIR.mkdir(parents=True,exist_ok=True)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def atomic(obj,p):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix(p.suffix+'.tmp');save_json(obj,t);os.replace(t,p)
def event(kind,**kw):
    obj=dict(time_utc=datetime.now(timezone.utc).isoformat(),event=kind,**kw)
    p=RUN/'provenance'/'execution_events.jsonl';p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('a',encoding='utf-8') as f:f.write(json.dumps(obj,ensure_ascii=False)+'\n')
    print(json.dumps(obj,ensure_ascii=False),flush=True)
def verify_source():
    m=load_json(ROOT/'source_tree_manifest.json');n=0
    for e in m['entries']:
        if e['type']!='blob':continue
        b=(SOURCE/e['path']).read_bytes()
        if hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()!=e['sha']:raise RuntimeError('Source changed: '+e['path'])
        n+=1
    return n
def sites():return [s for s in PAPER_SITES if (C.RAW_DATA_DIR/f'station_{s}.csv').exists()]
def data():
    ss=sites()
    if not ss:raise RuntimeError('No available original paper station CSV')
    return prepare_all(ss)
def detect(args):
    import torch
    from wqrag.detection import run_station,results_to_table3
    if not torch.cuda.is_available():raise RuntimeError('GPU training requested but CUDA unavailable')
    event('detector_environment',python=sys.executable,torch=torch.__version__,cuda=torch.version.cuda,gpu=torch.cuda.get_device_name(0),source_files_verified=verify_source())
    all_results={};prepared={}
    for sid in sites():
        sd=prepare_all([sid])[sid];prepared[sid]=sd
        p=C.RESULTS_DIR/f'detection_{sid}.json'
        if p.exists():
            old=load_json(p)
            ep=C.RESULTS_DIR/f'training_environment_{sid}.json'
            prior_env=load_json(ep) if ep.exists() else {}
            if set(old.get('models',{}))==set(C.MODEL_ORDER) and old['n_test']==len(sd.test) and prior_env.get('torch')==torch.__version__:
                all_results[sid]=old;event('detector_checkpoint_reused',station=sid);continue
        if p.exists():
            import shutil
            archive=RUN/'provenance'/('previous_detector_'+sid+'_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
            archive.mkdir(parents=True,exist_ok=True)
            for oldp in (p,C.RESULTS_DIR/f'scores_{sid}.npz',C.RESULTS_DIR/f'training_environment_{sid}.json',C.MODELS_DIR/f'PatchTST_{sid}.pt',C.MODELS_DIR/f'LSTM-AE_{sid}.pt'):
                if oldp.exists():shutil.copy2(oldp,archive/oldp.name)
        event('detector_started',station=sid,summary=sd.summary(),max_epochs=C.TRAINING['epochs'])
        out=run_station(sd,tuple(C.MODEL_ORDER),train_cfg=dict(C.TRAINING))
        all_results[sid]=out
        atomic({'device':'cuda','torch':torch.__version__,'cuda':torch.version.cuda,'gpu':torch.cuda.get_device_name(0),'source_commit':'a844eeac24de096ee065ec682b517ebb1e2cd82d'},C.RESULTS_DIR/f'training_environment_{sid}.json')
        results_to_table3(all_results).to_csv(C.TABLES_DIR/'table3_detection_performance.csv',index=False)
        event('detector_completed',station=sid,F1={k:v['F1'] for k,v in out['models'].items()})
        torch.cuda.empty_cache()
    station_table(prepared).to_csv(C.TABLES_DIR/'table1_stations.csv',index=False)
    atomic({'available_author_supplement_stations':sites(),'unavailable_original_stations':[s for s in PAPER_SITES if s not in sites()],'printed_main_text_unavailable_site':'03351000','supplement_author_site':'03353200','explicit_supplement_mapping':True},RUN/'provenance'/'station_availability.json')
def snapshot():
    from wqrag.knowledge_base import kb_inventory
    inv=kb_inventory();files=[]
    for _,folder in C.KB_CATEGORIES.values():
        for p in sorted(Path(folder).glob('*')):
            if p.is_file() and p.suffix.lower() in ('.pdf','.txt','.md','.html') and not p.name.startswith(('_','.')) and not p.name.upper().startswith(('README','MANIFEST')):
                files.append({'path':str(p.relative_to(RUN)),'bytes':p.stat().st_size,'sha256':sha(p)})
    identity=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
    return {'document_count':len(files),'inventory':inv,'files':files,'snapshot_sha256':identity,'exact_author_original_files_verified':False}
def index(args):
    from wqrag.knowledge_base import build_rag_backend
    snap=snapshot()
    if snap['document_count']!=25:raise RuntimeError(f"Need manifest25 documents, found {snap['document_count']}")
    old=RUN/'provenance'/'kb_snapshot.json'
    if old.exists() and load_json(old)['snapshot_sha256']!=snap['snapshot_sha256']:raise RuntimeError('KB changed after indexing; use a new run directory')
    atomic(snap,old)
    vs,ret=build_rag_backend()
    indexed_sources={m.get('source') for m in vs._collection.get(include=['metadatas'])['metadatas']}
    expected_sources={Path(x['path']).name for x in snap['files']}
    if indexed_sources!=expected_sources:raise RuntimeError('Indexed sources differ from frozen25-doc inventory: '+str(expected_sources-indexed_sources))
    atomic({**snap,'indexed_chunks':vs._collection.count(),'chunk_size':C.CHUNK_SIZE,'chunk_overlap':C.CHUNK_OVERLAP,'embedding':C.EMBEDDING_MODEL,'retriever_k':C.RETRIEVER_K,'fetch_k':C.RETRIEVER_FETCH_K,'lambda':C.RETRIEVER_LAMBDA,'vector_store_path':str(C.CHROMA_DB_DIR),'windows_ascii_path_workaround':True,'compatibility_evidence':'provenance/chroma_unicode_probe.json'},RUN/'provenance'/'kb_index.json')
    event('index_completed',documents=25,chunks=vs._collection.count(),snapshot=snap['snapshot_sha256'])
def backend(stage):
    from wqrag.knowledge_base import build_rag_backend
    from langchain_core.runnables import RunnableLambda
    old=load_json(RUN/'provenance'/'kb_snapshot.json')
    if snapshot()['snapshot_sha256']!=old['snapshot_sha256']:raise RuntimeError('KB snapshot mismatch')
    vs,ret=build_rag_backend()
    def observe(q):
        docs=ret.invoke(q)
        p=RUN/'provenance'/'retrieval_traces.jsonl'
        with TRACE_LOCK, p.open('a',encoding='utf-8') as f:
            f.write(json.dumps({'stage':stage,'query':q,'chunks':[{'metadata':d.metadata,'text':d.page_content} for d in docs]},ensure_ascii=False,default=str)+'\n')
        return docs
    return RunnableLambda(observe)
def anomalies(sid,n):
    from wqrag.explainer import extract_anomalies
    sd=prepare_all([sid])[sid];d=load_json(C.RESULTS_DIR/f'detection_{sid}.json');s=np.load(C.RESULTS_DIR/f'scores_{sid}.npz')
    aa=extract_anomalies(sd,s['PatchTST_test'],d['models']['PatchTST']['threshold'],top_n=n)
    event('anomaly_selection',station=sid,requested=n,actual=len(aa),unique_peak_timestamps=len({a['timestamp'] for a in aa}),flagged_test_windows=int((s['PatchTST_test']>d['models']['PatchTST']['threshold']).sum()))
    return aa
def good(r):return bool(r.get('explanation','').strip()) and not r['explanation'].startswith('Error')
def generate_list(aa,ret,model,p,stage):
    from wqrag.explainer import make_full_chain,generate_explanations
    chain=make_full_chain(ret,model);old=load_json(p) if p.exists() else []
    allowed={(a['rank'],a['window_index']) for a in aa}
    if any((r['rank'],r['window_index']) not in allowed or r.get('llm_model')!=model for r in old):raise RuntimeError('Incompatible generation checkpoint')
    by={(r['rank'],r['window_index']):r for r in old if good(r)}
    def work(a):
        for attempt in range(1,4):
            r=generate_explanations([a],chain,model=model,verbose=False)[0]
            if good(r):return r
            event('generation_transport_error',stage=stage,station=a['station_id'],rank=a['rank'],attempt=attempt,error=r['explanation'])
            time.sleep(2*attempt)
        raise RuntimeError('Repeated generation failure; checkpoint preserved')
    todo=[a for a in aa if (a['rank'],a['window_index']) not in by]
    workers=int(os.environ.get('WQRAG_GENERATION_WORKERS','1'))
    if workers not in (1,2):raise RuntimeError('Only one or two concurrent original requests supported')
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0,len(todo),workers):
            futures={pool.submit(work,a):a for a in todo[start:start+workers]}
            for future in as_completed(futures):
                a=futures[future];by[(a['rank'],a['window_index'])]=future.result()
                atomic([by[(x['rank'],x['window_index'])] for x in aa if (x['rank'],x['window_index']) in by],p)
                if len(by)%5==0 or len(by)==len(aa):event('generation_progress',stage=stage,model=model,file=str(p),completed=len(by),total=len(aa),parallel_requests=workers)
    return [by[(a['rank'],a['window_index'])] for a in aa]
def explain(args):
    ret=backend('explanations');scopes=[]
    for sid in sites():
        aa=anomalies(sid,C.N_EXPLANATIONS_PER_STATION)
        if not aa:
            atomic([],C.EXPLANATIONS_DIR/f'explanations_{sid}.json');event('no_detected_windows',station=sid);continue
        rr=generate_list(aa,ret,C.LLM_PRIMARY,C.EXPLANATIONS_DIR/f'explanations_{sid}.json','explanations')
        scopes.append({'station':sid,'requested':50,'actual':len(rr),'unique_peak_timestamps':len({r['timestamp'] for r in rr})})
    atomic({'stations':scopes,'no_padding_or_threshold_change':True,'knowledge_snapshot':load_json(RUN/'provenance'/'kb_snapshot.json')['snapshot_sha256']},C.EXPLANATIONS_DIR/'generation_scope.json')
def ablate(args):
    from wqrag.explainer import run_ablation
    ret=backend('ablation');aa=load_json(C.EXPLANATIONS_DIR/f'explanations_{C.PRIMARY_STATION}.json')[:C.N_ABLATION]
    if not aa:raise RuntimeError('No primary-station anomalies for ablation')
    p=C.EXPLANATIONS_DIR/f'ablation_{C.PRIMARY_STATION}.json';res=load_json(p) if p.exists() else {k:[] for k in C.ABLATION_CONFIGS}
    completed=min(len(res[k]) for k in C.ABLATION_CONFIGS)
    if len({len(res[k]) for k in res})!=1:raise RuntimeError('Inconsistent ablation checkpoint lengths')
    for a in aa[completed:]:
        for attempt in range(1,4):
            one=run_ablation([a],ret,model=C.LLM_PRIMARY,n=1)
            if all(good(v[0]) for v in one.values()):break
            event('ablation_transport_error',rank=a['rank'],attempt=attempt);time.sleep(attempt*2)
        if not all(good(v[0]) for v in one.values()):raise RuntimeError('Ablation failure')
        for k in res:res[k]+=one[k]
        atomic(res,p);event('ablation_progress',completed=len(res[C.ABLATION_CONFIGS[0]]),total=len(aa))
def compare(args):
    ret=backend('llm_comparison');aa=load_json(C.EXPLANATIONS_DIR/f'explanations_{C.PRIMARY_STATION}.json')[:C.N_LLM_COMPARISON]
    if not aa:raise RuntimeError('No primary-station anomalies for paired comparison')
    out={}
    for model in (C.LLM_PRIMARY,C.LLM_COMPARISON):
        pp=C.EXPLANATIONS_DIR/f'comparison_{model.replace(":","_")}_{C.PRIMARY_STATION}.json'
        out[model]=generate_list(aa,ret,model,pp,'llm_comparison')
        atomic(out,C.EXPLANATIONS_DIR/f'llm_comparison_{C.PRIMARY_STATION}.json')
    atomic({'requested_per_model':50,'actual_per_model':len(aa),'unique_peak_timestamps':len({a['timestamp'] for a in aa}),'same_ranked_windows':True,'no_padding':True},C.EXPLANATIONS_DIR/'comparison_scope.json')
def evaluate(args):
    from wqrag.evaluation import evaluate_many,table4_explanation_quality,table5_ablation,table6_llm_comparison,extreme_events,table7_extreme_events,parameter_breakdown
    from wqrag.detection import detection_metrics,results_to_table3
    dd=data();allres={};checks={}
    for sid,sd in dd.items():
        d=load_json(C.RESULTS_DIR/f'detection_{sid}.json');z=np.load(C.RESULTS_DIR/f'scores_{sid}.npz')
        assert np.array_equal(z['labels'],sd.test_labels)
        for name in C.MODEL_ORDER:
            mm=detection_metrics(z['labels'],z[f'{name}_pred'],z[f'{name}_test'] if name in ('PatchTST','LSTM-AE') else None)
            for k,v in mm.items():
                ov=d['models'][name][k]
                assert (v is None and ov is None) or np.isclose(v,ov,equal_nan=True),f'{sid} {name} {k}'
        checks[sid]={'test_N':len(sd.test),'positive_count':int(sd.test_labels.sum()),'all_four_metrics_recomputed_equal':True};allres[sid]=d
    results_to_table3(allres).to_csv(C.TABLES_DIR/'table3_detection_performance.csv',index=False)
    rr=[]
    for sid in dd:rr+=load_json(C.EXPLANATIONS_DIR/f'explanations_{sid}.json')
    assert all(good(r) for r in rr)
    ev=evaluate_many(rr);ev.to_csv(C.TABLES_DIR/'explanation_scores_all.csv',index=False)
    table4_explanation_quality(ev).to_csv(C.TABLES_DIR/'table4_explanation_quality.csv',index=False)
    ab=load_json(C.EXPLANATIONS_DIR/f'ablation_{C.PRIMARY_STATION}.json')
    table5_ablation(ab).to_csv(C.TABLES_DIR/'table5_ablation.csv',index=False)
    comp=load_json(C.EXPLANATIONS_DIR/f'llm_comparison_{C.PRIMARY_STATION}.json')
    t6,paired=table6_llm_comparison(comp);t6.to_csv(C.TABLES_DIR/'table6_llm_comparison.csv',index=False);paired.to_csv(C.TABLES_DIR/'table6_paired_differences.csv')
    events={sid:extreme_events(sd) for sid,sd in dd.items()}
    for sid,ee in events.items():ee.to_csv(C.TABLES_DIR/f'extreme_events_{sid}.csv',index=False)
    table7_extreme_events(events).to_csv(C.TABLES_DIR/'table7_extreme_events.csv',index=False)
    parameter_breakdown(events).to_csv(C.TABLES_DIR/'extreme_parameter_breakdown.csv')
    atomic({'source_files_verified':verify_source(),'detectors':checks,'explanation_records':len(rr),'explanation_distinct_peak_times':len({(r['station_id'],r['timestamp']) for r in rr}),'ablation_records_per_condition':{k:len(v) for k,v in ab.items()},'comparison_records_per_model':{k:len(v) for k,v in comp.items()},'comparison_wins_ties_losses':paired.attrs,'kb':load_json(RUN/'provenance'/'kb_index.json'),'unavailable_author_supplement_stations':[s for s in PAPER_SITES if s not in dd],'unavailable_printed_main_text_site':'03351000','explicit_supplement_mapping':{'03351000':'03353200'},'original_automatic_scores_are_pattern_checks_not_causal_truth':True},C.RESULTS_DIR/'final_validation.json')
    event('evaluation_completed',stations=len(dd),explanations=len(rr),comparison_per_model={k:len(v) for k,v in comp.items()})
def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['detect','index','explain','ablate','compare','evaluate']);args=ap.parse_args();C.ensure_dirs();verify_source()
    {'detect':detect,'index':index,'explain':explain,'ablate':ablate,'compare':compare,'evaluate':evaluate}[args.stage](args)
if __name__=='__main__':main()
