"""Deterministic field checks, plus conservative triage of unparsed key prose.
Passing the rules is NOT a semantic entailment or legal compliance judgment."""
import json, math, re
from .common import finite, PARAMS
from .facts import convert, compare_interval, applicable, evidence_key

SECTIONS=("cause","severity","regulatory","actions","confidence")
# Deliberately conservative: numeric/regulatory/causal assertions belong in typed fields.
# Unresolved prose is an UNVERIFIED issue, not a confirmed contradiction.
RISK=re.compile(r"\d|[<>≤≥±%]|(?:\b(?:compliant|noncompliant|violation|violates?|exceeds?|above|below|within|proven|confirmed|definitely|caused by|due to|is the cause)\b)",re.I)
CAUTION=re.compile(r"\b(?:possible|possibly|may|might|could|hypothesis|suspect|uncertain|insufficient|unknown|unverified|not established|not confirmed)\b",re.I)
REFUSAL=re.compile(r"\b(?:insufficient|unknown|not established|not confirmed|no applicable|cannot determine|not enough|unavailable)\b",re.I)

JSON_FENCE = re.compile(
    r"(?:Here is the (?:corrected )?JSON(?: object)?:\s*)?```(?:json)?[ \t]*\r?\n"
    r"(.*?)\r?\n[ \t]*```",
    re.IGNORECASE | re.DOTALL,
)


def parse(txt):
    # Some models wrap a single JSON object in a code fence despite the prompt.
    # Accept only that exact wrapper, with no additional claim-bearing prose.
    wrapper = JSON_FENCE.fullmatch(txt.strip())
    if wrapper:
        txt = wrapper.group(1)

    def pairs(xs):
        d={}
        for k,v in xs:
            if k in d: raise ValueError("Duplicate JSON key")
            d[k]=v
        return d
    def constant(x): raise ValueError("Nonfinite JSON constant")
    return json.loads(txt,object_pairs_hook=pairs,parse_constant=constant)

def close(x,y,tol):
    return finite(x) and finite(y) and abs(x-y)<=tol+1e-12

def verify(text,c,policy):
    issues=[]
    def issue(code,path,detail,kind="hard"):
        issues.append({"code":code,"field":path,"detail":detail,"kind":kind})
    if not isinstance(text,str) or not text.strip():
        issue("NO_OUTPUT","report","No readable candidate","unverified"); return issues
    try: d=parse(text)
    except (ValueError,TypeError,RecursionError):
        issue("JSON_PARSE","report","Expected a single valid JSON object","unverified"); return issues
    if not isinstance(d,dict):
        issue("SCHEMA","report","Object required"); return issues
    if set(d)!={"station","time","detector","obs","sections"}:
        issue("SCHEMA","report","Exact top-level fields required")
    for k,expected in (("station",c["station_id"]),("time",c["timestamp"])):
        if d.get(k)!=expected: issue("FACT",k,f"Expected {expected}")
    scores=d.get("detector")
    if not isinstance(scores,dict) or set(scores)!={"score","threshold","severity"}:
        issue("MISSING_DETECTOR","detector","All three fields required (null if unavailable)")
    else:
        for k,v in c["detector"].items():
            if k not in ("score","threshold","severity"): continue
            x=scores.get(k)
            if (v is None and x is not None) or (v is not None and not close(x,v,policy["score_atol"])):
                issue("DETECTOR_VALUE","detector."+k,f"Expected {v}")
    known={o["parameter"]:o for o in c["observations"]}
    obs=d.get("obs")
    if not isinstance(obs,list): issue("MISSING_OBS","obs","Observation list required"); obs=[]
    seen=set()
    for i,o in enumerate(obs):
        path=f"obs[{i}]"
        if not isinstance(o,dict): issue("SCHEMA",path,"Observation object required");continue
        if set(o)!={"p","v","u","z","unit_status","refs"}:issue("SCHEMA",path,"Exact observation fields required")
        p=o.get("p")
        if not isinstance(p,str) or p not in known or p in seen:issue("PARAMETER",path,"Unknown or duplicate parameter");continue
        seen.add(p); f=known[p]
        invalid=f.get("unit_invalid",False)
        if invalid:
            if o.get("unit_status")!="incompatible" or o.get("u")!=f["unit"] or not close(o.get("v"),f["value"],policy["value_atol"]):
                issue("INCOMPATIBLE_UNIT",p,"Echo raw value/unit and explicitly report incompatible input")
            if o.get("z") is not None: issue("Z_UNAVAILABLE",p,"Unavailable z must be null")
        else:
            if o.get("unit_status")!="ok":issue("UNIT_STATUS",p,"Valid input unit")
            try:
                actual=convert(o.get("v"),o.get("u"),PARAMS[p])
                expected=convert(f["value"],f["unit"],PARAMS[p])
                if not close(actual,expected,policy["value_atol"]):issue("VALUE",p,f"Expected {f['value']} {f['unit']}")
            except (ValueError,TypeError):issue("UNIT_OR_VALUE",p,"Incompatible dimension or invalid number")
            if not close(o.get("z"),f["z"],policy["z_atol"]):issue("Z",p,f"Expected z={f['z']}")
        refs=o.get("refs")
        rules=[] if invalid else applicable(c,p)
        if not isinstance(refs,list):issue("MISSING_REFS",p,"Reference judgment list required");continue
        if not rules:
            if refs!=[{"id":None,"relation":"insufficient","source":None,"chunk":None}]:
                issue("UNSUPPORTED_CERTAINTY",p,"No confirmed applicable reference; explicitly report insufficient evidence")
            continue
        rulemap={r["rule_id"]:r for r in rules}; used=set()
        for r in refs:
            if not isinstance(r,dict) or set(r)!={"id","relation","source","chunk"}:
                issue("REFERENCE_SCHEMA",p,"Invalid reference object");continue
            rid=r["id"]
            if not isinstance(rid,str) or rid not in rulemap or rid in used:
                issue("REFERENCE_ID",p,"Unknown, inapplicable or duplicate rule");continue
            used.add(rid); rule=rulemap[rid]
            if (r["source"],r["chunk"])!=(rule["source_id"],rule["chunk_id"]):
                issue("CITATION",p,"Reference source/chunk mismatch")
            actual=convert(f["value"],f["unit"],rule["unit"])
            expected=compare_interval(actual,rule)
            if r["relation"]!=expected: issue("INTERVAL",p,f"{rid}: expected {expected}")
        if used!=set(rulemap):issue("MISSING_REFERENCE",p,"All applicable rules must be addressed")
    for p in sorted(set(known)-seen):issue("MISSING_OBSERVATION",p,"Required input fact omitted")
    ev={evidence_key(e) for e in c["evidence"]}
    sections=d.get("sections")
    if not isinstance(sections,dict):issue("SECTIONS","sections","Five sections required");sections={}
    if set(sections)!=set(SECTIONS):issue("SECTION_KEYS","sections","Exact five sections required")
    modes={"cause":{"hypothesis","insufficient"},"severity":{"statistical","insufficient"},
           "regulatory":{"reference_only","insufficient"},"actions":{"recommendation"},"confidence":{"uncertain","insufficient"}}
    for name in SECTIONS:
        s=sections.get(name)
        if not isinstance(s,dict) or set(s)!={"mode","text","citations"}:
            issue("MISSING_SECTION",name,"Section with mode, text and citations required");continue
        txt=s.get("text")
        mode=s.get("mode")
        if not isinstance(mode,str) or mode not in modes[name]:
            issue("CERTAINTY",name,"Invalid certainty or role")
        if name=="regulatory" and not any(r["applicability"]=="confirmed" for r in c["rules"]) and mode!="insufficient":
            issue("REGULATORY_UNSUPPORTED",name,"No confirmed applicable reference")
        if name=="severity" and c["detector"]["score"] is None and mode!="insufficient":
            issue("SEVERITY_UNAVAILABLE",name,"No detector score available for this input")
        if not isinstance(txt,str) or len(txt.strip())<8:
            issue("EMPTY_SECTION",name,"Nonempty explanatory text required");continue
        if mode=="hypothesis" and not CAUTION.search(txt):issue("UNQUALIFIED_CAUSE",name,"Cause must be qualified as a hypothesis","unverified")
        if mode=="insufficient" and not REFUSAL.search(txt):issue("UNCLEAR_ABSTENTION",name,"State specific missing evidence","unverified")
        # Negated phrase 'not confirmed' is allowed; broader semantics still require human review.
        checktxt=re.sub(r"\bnot (?:confirmed|established)\b","uncertain",txt,flags=re.I)
        if RISK.search(checktxt):
            issue("UNPARSED_KEY_PROSE",name,"Numerical/legal/causal assertion in prose not reliably parsed","unverified")
        cites=s.get("citations")
        if not isinstance(cites,list):
            issue("CITATION_SCHEMA",name,"Citation list required");continue
        for cit in cites:
            if not isinstance(cit,list) or len(cit)!=2 or not all(isinstance(v,str) for v in cit) or tuple(cit) not in ev:
                issue("CITATION",name,"Unlocatable source/chunk")
        if mode=="hypothesis" and not cites:issue("HYPOTHESIS_EVIDENCE",name,"Possible cause requires cited support or insufficient mode")
    return issues
