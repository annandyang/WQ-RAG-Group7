"""Strict same-GPU verification of the eight persisted WQ-RAG checkpoints.

Run with reproduction/.venv-gpu/Scripts/python.exe and optional --run-root.
A stdlib-only parent records the real worker exit code. No training is performed.
Existing proof files and referenced historical workers remain traceable.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
DEFAULT_RUN=ROOT/'runs/full_reproduction_20261202'
COMMIT='a844eeac24de096ee065ec682b517ebb1e2cd82d'
WORKER_CODE=r'''import hashlib,json,pathlib,sys
sys.dont_write_bytecode=True
root=pathlib.Path(r'D:/YXD/研究生/研一上/hrb/reproduction')
run=pathlib.Path(sys.argv[3]).resolve()
sys.path.insert(0,str(root/'source/WQ-RAG-master'))
import numpy as np
import torch
from wqrag import config as C
from wqrag.models import build_model
from wqrag.preprocessing import StationData
from wqrag.detection import score_windows,detection_metrics
from wqrag.utils import set_seed
mode,receipt=sys.argv[1:3]
torch.set_num_threads(4)
torch.set_num_interop_threads(1)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
pairs=[('01646500','PatchTST')] if mode=='first' else [(s,m) for s in ['01646500','03353200','11447650','14211010'] for m in ['PatchTST','LSTM-AE']]
records=[]
manifest=json.loads((root/'source_tree_manifest.json').read_text(encoding='utf-8'))
verified=0
for entry in manifest['entries']:
 if entry['type']!='blob':continue
 payload=(root/'source/WQ-RAG-master'/entry['path']).read_bytes()
 assert hashlib.sha1(b'blob '+str(len(payload)).encode()+b'\0'+payload).hexdigest()==entry['sha']
 verified+=1
assert verified==61
artifact_paths=set()
for sid,name in pairs:
 for p in [run/'data/processed'/('station_'+sid+'.npz'),run/'data/raw'/('station_'+sid+'.csv'),
           run/'results'/('detection_'+sid+'.json'),run/'results'/('scores_'+sid+'.npz'),
           run/'results/models'/(name+'_'+sid+'.pt')]:
  artifact_paths.add(p)
inventory=[{'path':str(p.relative_to(run)),'bytes':p.stat().st_size,'sha256':sha(p)}
           for p in sorted(artifact_paths)]
for sid,name in pairs:
 set_seed(42)
 sd=StationData.load(run/'data/processed'/('station_'+sid+'.npz'))
 detection=json.loads((run/'results'/('detection_'+sid+'.json')).read_text(encoding='utf-8'))
 weight=run/'results/models'/(name+'_'+sid+'.pt')
 scorefile=run/'results'/('scores_'+sid+'.npz')
 wsha,ssha=sha(weight),sha(scorefile)
 with np.load(scorefile,allow_pickle=False) as z:
  target=z[name+'_test'].copy();saved_pred=z[name+'_pred'].copy();labels=z['labels'].copy()
 model=build_model(name,sd.n_features).to('cuda')
 state=torch.load(weight,map_location='cuda',weights_only=True)
 model.load_state_dict(state,strict=True)
 actual=score_windows(model,sd.test,device='cuda',batch=256)
 torch.cuda.synchronize()
 theta=detection['models'][name]['threshold']
 predicted=(actual>theta).astype(int)
 absolute=np.abs(actual.astype(np.float64)-target.astype(np.float64))
 relative=absolute/np.maximum(np.abs(target.astype(np.float64)),np.finfo(np.float64).tiny)
 close=bool(np.allclose(actual,target,rtol=1e-5,atol=1e-7,equal_nan=False))
 record={'station_id':sid,'model':name,'N':len(actual),'positive_count':int(labels.sum()),
  'rtol':1e-5,'atol':1e-7,'allclose':close,'array_equal':bool(np.array_equal(actual,target)),'max_absolute_difference':float(absolute.max()),
  'max_relative_difference':float(relative.max()),'prediction_class_difference_count':int(np.count_nonzero(predicted!=saved_pred)),
  'saved_scores_match_saved_predictions':bool(np.array_equal((target>theta).astype(int),saved_pred)),
  'test_labels_match_processed':bool(np.array_equal(labels,sd.test_labels)),
  'finite_forward_scores':bool(np.isfinite(actual).all()),'threshold':theta,
  'weight_path':str(weight),'weight_sha256':wsha,'score_file_sha256':ssha,
  'weight_hash_unchanged':sha(weight)==wsha,'score_file_hash_unchanged':sha(scorefile)==ssha,
  'weights_only':True,'map_location':'cuda','score_batch_size':256,
  'stored_score_metrics':detection_metrics(labels,saved_pred,target),
  'fresh_gpu_metrics':detection_metrics(labels,predicted,actual)}
 records.append(record)
 print(json.dumps({k:record[k] for k in ['station_id','model','allclose','max_absolute_difference','max_relative_difference','prediction_class_difference_count']}),flush=True)
 del model,state
inputs_unchanged=all(sha(run/item['path'])==item['sha256'] for item in inventory)
result={'source_files_verified':verified,'source_commit_sha':manifest['commit_sha'],
 'source_manifest_sha256':sha(root/'source_tree_manifest.json'),'artifact_hashes':inventory,
 'all_input_hashes_unchanged':inputs_unchanged,
 'worker_status':'all_strict_matches' if inputs_unchanged and all(x['allclose'] and x['weight_hash_unchanged'] and x['score_file_hash_unchanged'] and x['saved_scores_match_saved_predictions'] and x['test_labels_match_processed'] and x['prediction_class_difference_count']==0 for x in records) else 'mismatch',
 'torch_version':torch.__version__,'cuda_version':torch.version.cuda,'cudnn_version':torch.backends.cudnn.version(),
 'device':torch.cuda.get_device_name(0),'float32_matmul_precision':torch.get_float32_matmul_precision(),
 'cuda_matmul_allow_tf32':torch.backends.cuda.matmul.allow_tf32,'cudnn_allow_tf32':torch.backends.cudnn.allow_tf32,
 'cudnn_deterministic':torch.backends.cudnn.deterministic,'cudnn_benchmark':torch.backends.cudnn.benchmark,
 'model_records':records,'max_cuda_memory_allocated_MiB':torch.cuda.max_memory_allocated()/1024**2}
pathlib.Path(receipt).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
raise SystemExit(0 if result['worker_status']=='all_strict_matches' else 2)
'''

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def write(path,value):
    temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    os.replace(temporary,path)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root',type=Path,default=DEFAULT_RUN)
    parser.add_argument('--timeout',type=float,default=180,help='Maximum seconds per inference worker')
    args=parser.parse_args()
    run=args.run_root.resolve()
    if ROOT.drive.upper()!='D:' or run.drive.upper()!='D:' or not run.is_relative_to(ROOT):
        raise RuntimeError('Run root must remain in this D: reproduction project')
    if args.timeout<=0:raise ValueError('Timeout must be positive')
    python=ROOT/'.venv-gpu/Scripts/python.exe'
    if not python.is_file():raise FileNotFoundError(python)
    sys.dont_write_bytecode=True
    os.environ['WQRAG_ROOT']=str(run)
    os.environ['PYTHONDONTWRITEBYTECODE']='1'
    os.environ['PYTHONIOENCODING']='utf-8'
    for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','NUMEXPR_NUM_THREADS']:
        os.environ[key]='4'
    for key,relative in {'TEMP':'tmp','TMP':'tmp','TMPDIR':'tmp','TORCH_HOME':'cache/torch',
                         'CUDA_CACHE_PATH':'cache/cuda','XDG_CACHE_HOME':'cache/xdg',
                         'MPLCONFIGDIR':'cache/matplotlib'}.items():
        directory=ROOT/relative
        directory.mkdir(parents=True,exist_ok=True)
        os.environ[key]=str(directory)
    provenance=run/'provenance'
    provenance.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+str(os.getpid())
    worker=provenance/('gpu_weight_forward_'+stamp+'.worker.py')
    worker.write_text(WORKER_CODE,encoding='utf-8')
    proof=provenance/'gpu_weight_forward_verification.json'
    if proof.exists():
        shutil.copy2(proof,provenance/('gpu_weight_forward_verification.previous_'+stamp+'.json'))
    report={'schema_version':2,'started_at_utc':datetime.now(timezone.utc).isoformat(),
            'status':'running','source_commit_sha':COMMIT,'source_commit':COMMIT,
            'run_root':str(run),'device':'cuda','python':str(python),
            'scope':'Fresh GPU checkpoint forward passes; no training; strict rtol1e-5/atol1e-7',
            'controller_script':str(Path(__file__).resolve()),'controller_script_sha256':sha(__file__),
            'worker_script':str(worker),'worker_script_sha256':sha(worker),
            'cpu_threads':4,'training_performed':False,'model_and_score_files_modified':False}
    def save():write(proof,report)
    def execute(mode):
        receipt=provenance/('gpu_weight_forward_'+stamp+'.'+mode+'.worker.json')
        stdout=provenance/('gpu_weight_forward_'+stamp+'.'+mode+'.stdout.log')
        stderr=provenance/('gpu_weight_forward_'+stamp+'.'+mode+'.stderr.log')
        command=[str(python),'-B','-u','-X','faulthandler',str(worker),mode,str(receipt),str(run)]
        before=time.monotonic()
        with stdout.open('w',encoding='utf-8') as out,stderr.open('w',encoding='utf-8') as err:
            try:
                process=subprocess.run(command,cwd=str(ROOT),env=os.environ.copy(),stdout=out,stderr=err,
                    timeout=args.timeout,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                code=process.returncode
                timed_out=False
            except subprocess.TimeoutExpired:
                code=None
                timed_out=True
        data=json.loads(receipt.read_text(encoding='utf-8')) if receipt.is_file() else {}
        observed={'parent_observed_exit_code':code,
            'parent_observed_exit_hex':None if code is None else f'0x{code&0xffffffff:08X}',
            'timed_out':timed_out,'elapsed_seconds':time.monotonic()-before,
            'command':command,'worker_receipt':str(receipt),'stdout_log':str(stdout),
            'stderr_log':str(stderr),'worker':data}
        print(json.dumps({'mode':mode,'observed_exit':observed['parent_observed_exit_hex'],
            'worker_status':data.get('worker_status'),'model_count':len(data.get('model_records',[]))}),flush=True)
        return observed
    save()
    first=execute('first')
    report['first_potomac_patch_probe']=first
    save()
    if first['parent_observed_exit_code']==0 and first['worker'].get('worker_status')=='all_strict_matches':
        all_models=execute('all')
        report['all_models_process']=all_models
        data=all_models['worker']
        report['model_records']=data.get('model_records',[])
        report['artifact_hashes']=data.get('artifact_hashes',[])
        report['source_files_verified']=data.get('source_files_verified')
        report['source_manifest_sha256']=data.get('source_manifest_sha256')
        report['all_input_hashes_unchanged']=data.get('all_input_hashes_unchanged',False)
        report['parent_observed_exit_code']=all_models['parent_observed_exit_code']
        report['parent_observed_exit_hex']=all_models['parent_observed_exit_hex']
        report['status']='verified' if all_models['parent_observed_exit_code']==0 and data.get('worker_status')=='all_strict_matches' and len(report['model_records'])==8 else 'not_fully_verified'
        report['runtime']={key:data.get(key) for key in ['torch_version','cuda_version','cudnn_version',
            'device','float32_matmul_precision','cuda_matmul_allow_tf32','cudnn_allow_tf32',
            'cudnn_deterministic','cudnn_benchmark','max_cuda_memory_allocated_MiB']}
    else:
        report['status']='first_probe_failed_or_mismatched'
        report['model_records']=first['worker'].get('model_records',[])
        report['parent_observed_exit_code']=first['parent_observed_exit_code']
        report['parent_observed_exit_hex']=first['parent_observed_exit_hex']
    report['observed_worker_exit_code']=report['parent_observed_exit_code']
    report['observed_worker_exit_hex']=report['parent_observed_exit_hex']
    report['models_tested']=len(report['model_records'])
    report['models_verified']=sum(record['allclose'] for record in report['model_records'])
    report['classification_disagreement_windows']=sum(record['prediction_class_difference_count'] for record in report['model_records'])
    report['all_gpu_score_arrays_bitwise_equal']=len(report['model_records'])==8 and all(record['array_equal'] for record in report['model_records'])
    report['completed_at_utc']=datetime.now(timezone.utc).isoformat()
    report['process_exit_observed_by']='stdlib-only parent after subprocess.run returned'
    save()
    print(json.dumps({'status':report['status'],'models':report['models_tested'],
        'observed_worker_exit_code':report['observed_worker_exit_code'],'proof':str(proof)}),flush=True)
    return 0 if report['status']=='verified' else 1

if __name__=='__main__':
    raise SystemExit(main())
