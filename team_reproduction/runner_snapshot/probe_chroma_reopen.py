import os,sys,json,subprocess
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parent
if len(sys.argv)>1:
 import chromadb
 p=Path(sys.argv[2]); c=chromadb.PersistentClient(path=str(p))
 if sys.argv[1]=='write':
  col=c.create_collection('unicode_probe',metadata={'hnsw:space':'cosine'})
  x=np.random.default_rng(42).normal(size=(1200,16)).astype('float32'); col.add(ids=[str(i) for i in range(len(x))],embeddings=x)
 else:col=c.get_collection('unicode_probe')
 print(json.dumps({'mode':sys.argv[1],'count':col.count(),'query':col.query(query_embeddings=[[1.0]*16],n_results=1)['ids'],'bin_files':[str(x) for x in p.rglob('*.bin')]}))
else:
 out=[]
 for label,p in [('unicode',root/'tmp'/'réouverture'),('ascii',Path('D:/WQRAG_Runtime/probes/chroma_reopen_20261202'))]:
  if p.exists():raise RuntimeError('Preserve existing probe; choose a new path')
  for stage in ('write','read'):
   r=subprocess.run([sys.executable,__file__,stage,str(p)],capture_output=True,text=True,encoding='utf8')
   out.append({'path_type':label,'stage':stage,'path':str(p),'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr})
  print(json.dumps(out[-2:],ensure_ascii=False),flush=True)
 (root/'runs/full_reproduction_20261202/provenance/chroma_unicode_probe.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
