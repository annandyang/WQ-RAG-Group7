"""Small review upload; excludes raw data, NPZ, weights, model cache and index."""
import argparse,zipfile,json
from pathlib import Path
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--export-dir",required=True)
    p.add_argument("--evidence-dir")
    p.add_argument("--out",required=True)
    p.add_argument("--include-dev-evidence",action="store_true")
    a=p.parse_args()
    src=Path(a.export_dir)
    items=[(src/n,"export/"+n) for n in ("manifest.DRAFT.json","continuity.csv","counts.csv","seen.json","provenance.json")]
    rep=json.loads((src/"representatives.DRAFT.json").read_text(encoding="utf-8"))
    out=Path(a.out)
    if out.exists():raise FileExistsError(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for f,n in items:z.write(f,n)
        z.writestr("export/dev_representatives.json",json.dumps([c for c in rep if c["split"]=="dev"],ensure_ascii=False,indent=2))
        if a.evidence_dir:
            e=Path(a.evidence_dir)
            z.write(e/"retrieval_provenance.json","evidence/retrieval_provenance.json")
            if a.include_dev_evidence:
                z.write(e/"dev.evidence.json","evidence/dev.evidence.json")
        z.writestr("README.txt","Review-only export. No raw data, full corpus, detector weights, test outputs or human labels. Ensure permission before sharing passages.")
    print(out,round(out.stat().st_size/1024,1),"KB")
if __name__=="__main__":main()
