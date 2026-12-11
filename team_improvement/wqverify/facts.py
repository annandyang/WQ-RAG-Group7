from copy import deepcopy
from .common import PARAMS, canonical, finite, key_unique, sha

# Factors to canonical units; a dimension mismatch is never a valid conversion.
UNIT={
 "°C":("temperature",1), "C":("temperature",1),
 "µS/cm":("conductivity",1), "μS/cm":("conductivity",1), "uS/cm":("conductivity",1),
 "mS/cm":("conductivity",1000),
 "mg/L":("mass",1), "µg/L":("mass",.001), "μg/L":("mass",.001), "ug/L":("mass",.001),
 "pH":("ph",1), "1":("ph",1),
 "FNU":("turbidity_fnu",1)}
def convert(v, src, dst):
    if not finite(v) or src not in UNIT or dst not in UNIT or UNIT[src][0]!=UNIT[dst][0]:
        raise ValueError("Nonfinite number, unknown unit or incompatible dimension")
    return float(v)*UNIT[src][1]/UNIT[dst][1]

def compare_interval(value, rule):
    lo,hi=rule["lower"],rule["upper"]
    if lo is not None and (value<lo or (value==lo and not rule["lower_closed"])): return "below"
    if hi is not None and (value>hi or (value==hi and not rule["upper_closed"])): return "above"
    return "within"

def evidence_key(e): return (e["source_id"],e["chunk_id"])
def select_rules(case, catalog):
    """Catalog is a general, Dev-reviewed reference register, not case answer labels.
    Match explicit source text + applicability metadata; uncertain = not confirmed."""
    out=[]
    for r in catalog:
        if case["station_id"] not in r["stations"] or r["parameter"] not in {o["parameter"] for o in case["observations"]}: continue
        date=case["timestamp"][:10]
        if not r["valid_from"]<=date<=r["valid_to"]: continue
        for e in case["evidence"]:
            if e["source_id"]==r["source_id"] and r["exact_quote"] in e["text"]:
                x=deepcopy(r); x["chunk_id"]=e["chunk_id"]
                out.append(x); break
    return out

def validate_catalog(catalog, require_real=False):
    key_unique(catalog,lambda r:r["rule_id"])
    for r in catalog:
        for k in ("rule_id","source_id","exact_quote","parameter","unit","purpose","water_body","jurisdiction",
                  "valid_from","valid_to","applicability","review_note","reviewer","version","stations",
                  "lower","upper","lower_closed","upper_closed"):
            if k not in r: raise ValueError("Rule missing "+k)
        for k in ("rule_id","source_id","exact_quote","purpose","water_body","jurisdiction","review_note","reviewer","version"):
            if not isinstance(r[k],str) or not r[k].strip() or "REPLACE_ME" in r[k]: raise ValueError("Empty rule "+k)
        if r["parameter"] not in PARAMS: raise ValueError("Unknown parameter")
        convert(1,r["unit"],PARAMS[r["parameter"]])
        if r["applicability"] not in ("confirmed","uncertain"): raise ValueError("Invalid applicability")
        if not r["stations"] or "REPLACE_ME" in str(r["stations"]) or "REPLACE_ME" in r["valid_from"] or "REPLACE_ME" in r["valid_to"] or r["valid_from"]>r["valid_to"]: raise ValueError("Invalid scope")
        if r["lower"] is None and r["upper"] is None: raise ValueError("No bounds")
        if any(x is not None and not finite(x) for x in (r["lower"],r["upper"])): raise ValueError("Bad bounds")
        if r["lower"] is not None and r["upper"] is not None and r["lower"]>r["upper"]: raise ValueError("Reversed bounds")
        if type(r["lower_closed"]) is not bool or type(r["upper_closed"]) is not bool: raise ValueError("Bad endpoints")
        if require_real and ("DEMO" in r["source_id"].upper() or "DEMO" in r["rule_id"].upper()): raise ValueError("Demo rule in formal catalog")

def validate_case(c):
    for k in ("case_id","station_id","timestamp","split","kind","observations","evidence","rules","detector"):
        if k not in c: raise ValueError("Case missing "+k)
    if c["split"] not in ("dev","test"): raise ValueError("Invalid split")
    obs=key_unique(c["observations"],lambda o:o["parameter"])
    if set(obs)!=set(PARAMS): raise ValueError("Need all five parameters")
    key_unique(c["evidence"],evidence_key)
    for e in c["evidence"]:
        if not all(isinstance(e[k],str) and e[k].strip() for k in ("source_id","chunk_id","text")): raise ValueError("Missing evidence location/text")
    for p,o in obs.items():
        if not finite(o["value"]) or not finite(o["mean"]) or not finite(o["std"]) or o["std"]<=0: raise ValueError("Bad input stats")
        if o["z"] is not None and not finite(o["z"]): raise ValueError("Bad z")
        if o.get("unit_invalid"):
            if o["z"] is not None or c["kind"] not in ("controlled","demo"): raise ValueError("Invalid input only for controlled unit challenge")
        else:
            convert(o["value"],o["unit"],PARAMS[p])
            if o["z"] is None or abs((o["value"]-o["mean"])/o["std"]-o["z"])>1e-3:
                raise ValueError("Input z inconsistent with physical measurement and train statistics")
    for k in ("score","threshold","severity"):
        if k not in c["detector"] or (c["detector"][k] is not None and not finite(c["detector"][k])): raise ValueError("Bad detector field")
    if c["kind"]=="controlled" and any(c["detector"][k] is not None for k in ("score","threshold","severity")): raise ValueError("Controlled inputs must withhold detector scores")
    catalog=[{k:v for k,v in r.items() if k!="chunk_id"} for r in c["rules"]]
    validate_catalog(catalog,require_real=c["kind"]!="demo")
    ev={evidence_key(e):e for e in c["evidence"]}
    for r in c["rules"]:
        k=(r["source_id"],r["chunk_id"])
        if k not in ev or r["exact_quote"] not in ev[k]["text"]: raise ValueError("Rule evidence not present")
        if c["station_id"] not in r["stations"] or not r["valid_from"]<=c["timestamp"][:10]<=r["valid_to"]: raise ValueError("Rule out of scope")
    return c

def applicable(c,p):
    return [r for r in c["rules"] if r["parameter"]==p and r["applicability"]=="confirmed"]

def model_facts(c):
    # No split/version/oracle or private labels in prompts.
    return {k:c[k] for k in ("station_id","timestamp","observations","detector","evidence","rules")}
