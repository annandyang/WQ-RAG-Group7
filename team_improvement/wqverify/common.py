import csv, hashlib, json, math
from pathlib import Path

STATIONS = ("01646500", "03353200", "11447650", "14211010")
PARAMS = {"Temperature_C":"°C","Conductivity_uScm":"µS/cm","DO_mgL":"mg/L","pH":"pH","Turbidity_FNU":"FNU"}
EXPECTED = dict(zip(STATIONS, [(110,108,12,2),(85,68,9,2),(34,34,3,1),(20,16,3,1)]))
VERSIONS = ("original","facts","check","repair")
TYPES = ("numeric","boundary","unit","evidence")
LABELS = ("Supported","Contradicted","Insufficient")
def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)
def sha(obj): return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()
def file_sha(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()
def load(p): return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def dump(p,o):
    Path(p).write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
def new_dir(p):
    p=Path(p); p.mkdir(parents=True,exist_ok=False); return p
def write_csv(p, rows, fields):
    with Path(p).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
def read_csv(p):
    with Path(p).open(encoding="utf-8-sig",newline="") as f: return list(csv.DictReader(f))
def finite(v):
    return type(v) in (int,float) and math.isfinite(v)
def key_unique(rows, key):
    d={}
    for r in rows:
        k=key(r)
        if k in d: raise ValueError(f"Duplicate key {k}")
        d[k]=r
    return d
def index_cases(cases): return key_unique(cases,lambda c:c["case_id"])
def tree_sha(p):
    p=Path(p)
    return sha({f.relative_to(p).as_posix():file_sha(f) for f in sorted(p.rglob("*")) if f.is_file()})
def code_hashes():
    return {p.name:file_sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))}
