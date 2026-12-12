"""Build sealed inputs and run with a local exact model tag; no paid API or remote model."""
import json, os, time, urllib.request, urllib.parse, platform
from pathlib import Path
from .common import *
from .facts import select_rules, validate_case, validate_catalog
from .pipeline import run_four, SCHEMA
from .grounded import GROUNDED_GENERATION, COMPLETION_GUIDE, response_schema
from .controlled import build_pairs

def local_tags(url,model):
    u=urllib.parse.urlparse(url)
    if u.scheme!="http" or u.hostname not in ("localhost","127.0.0.1","::1"):
        raise ValueError("Only local Ollama endpoints are permitted")
    with urllib.request.urlopen(url.rstrip("/")+"/api/tags",timeout=10) as f: data=json.load(f)
    found=[x for x in data["models"] if x["name"]==model]
    if len(found)!=1 or not found[0].get("digest"):raise ValueError(f"Missing exact local model {model}; check ollama list")
    return found[0]

def prepare(evidence_path,catalog_path,out):
    raw=load(evidence_path); cat=load(catalog_path)
    validate_catalog(cat,require_real=True)
    for c in raw:
        if c["kind"]!="real":raise ValueError("Only actual exported cases here")
        c["rules"]=select_rules(c,cat)
        validate_case(c)
    dump(out,raw)
    print(f"Prepared {len(raw)} cases; applicable references:",sum(sum(r["applicability"]=="confirmed" for r in c["rules"]) for c in raw))

def build_split_pairs(cases, spec, split, *, real_only=False):
    if real_only:
        if split != "dev":
            raise ValueError("Real-only seals are restricted to development")
        if spec != []:
            raise ValueError("A real-only development seal requires an empty controlled spec")
        return [], []
    if any(pair["split"] != split for pair in spec):
        raise ValueError("Pair split mismatch")
    controlled, oracle = build_pairs(cases, spec)
    if len(controlled) != (8 if split == "dev" else 32):
        raise ValueError("Controlled case count mismatch")
    return controlled, oracle


def seal(cases_path,spec_path,policy_path,author_prompt,catalog_path,provenance_path,protocol_notes,out,split,*,real_only=False):
    cases=load(cases_path); spec=load(spec_path); policy=load(policy_path); cat=load(catalog_path); prov=load(provenance_path)
    validate_catalog(cat,require_real=True)
    ix=index_cases(cases)
    if len(cases)!=(6 if split=="dev" else 21) or any(c["kind"]!="real" or c["split"]!=split for c in cases):raise ValueError("Real sample split/count differs from protocol")
    for c in cases: validate_case(c)
    quota={s:EXPECTED[s][3] if split=="dev" else EXPECTED[s][2]-EXPECTED[s][3] for s in STATIONS}
    if {s:sum(c["station_id"]==s for c in cases) for s in STATIONS}!=quota:raise ValueError("Per-station quotas changed")
    # Compare against exported retrieval snapshot after clearing rule register.
    from copy import deepcopy
    raw=deepcopy(cases)
    for c in raw:
        c["rules"]=[]
    if sha(raw)!=prov[split+"_sha"]:raise ValueError("Real cases changed after evidence freeze")
    for c in cases:
        if c["rules"]!=select_rules(c,cat):raise ValueError("Rule catalogue mismatch")
    controlled,oracle=build_split_pairs(cases,spec,split,real_only=real_only)
    if policy["model"]!="llama3:8b":raise ValueError("Main experiment must use Llama3:8b")
    for k in ("value_atol","z_atol","score_atol"):
        if not finite(policy[k]) or policy[k]<0:raise ValueError("Bad tolerance")
    if not finite(policy["temperature"]) or policy["temperature"]<0 or type(policy["max_tokens"])!=int or policy["max_tokens"]<1:raise ValueError("Bad generation setting")
    if "num_ctx" in policy and (
        type(policy["num_ctx"]) is not int or policy["num_ctx"] <= policy["max_tokens"]
    ):
        raise ValueError("Context capacity must exceed the generation limit")
    if policy.get("structured_generation") not in (None, GROUNDED_GENERATION):
        raise ValueError("Unsupported structured generation policy")
    contract = COMPLETION_GUIDE if policy.get("structured_generation") else SCHEMA
    notes=Path(protocol_notes).read_text(encoding="utf-8-sig")
    if "REPLACE_ME" in notes or len(notes.strip())<100:raise ValueError("Fill and review protocol notes before sealing")
    if split=="test" and policy.get("dev_review_completed") is not True:raise ValueError("Dev and trial annotation must precede test seal")
    tag=local_tags(policy["ollama_url"],policy["model"])
    out=new_dir(out)
    dump(out/"real.json",cases); dump(out/"controlled.json",controlled); dump(out/"oracle.json",oracle)
    dump(out/"policy.json",policy); dump(out/"rules.json",cat);dump(out/"retrieval_provenance.json",prov)
    dump(out/"controlled_spec.json",spec)
    (out/"author_prompt.txt").write_text(Path(author_prompt).read_text(encoding="utf-8"),encoding="utf-8")
    (out/"evaluation_protocol.md").write_text(notes,encoding="utf-8")
    (out/"structured_schema.txt").write_text(contract,encoding="utf-8")
    lock={"split":split,"code":code_hashes(),"model":tag,"file_hashes":{f.name:file_sha(f) for f in sorted(out.iterdir()) if f.is_file()},
          "real_only_development":real_only,"real":len(cases),"controlled":len(controlled),"schema_sha":sha(contract),"python":platform.python_version()}
    dump(out/"LOCK.json",lock)
    print("Sealed inputs, prompts, settings, oracle, rules and code:",out)

def check_lock(folder):
    folder=Path(folder);lock=load(folder/"LOCK.json")
    for name,digest in lock["file_hashes"].items():
        if file_sha(folder/name)!=digest:raise ValueError(f"Frozen file changed: {name}")
    if code_hashes()!=lock["code"]:raise ValueError("Code changed after freeze; version amendment needed")
    return lock

def run(folder,kind,out):
    folder=Path(folder);lock=check_lock(folder);policy=load(folder/"policy.json")
    tag=local_tags(policy["ollama_url"],policy["model"])
    if tag["digest"]!=lock["model"]["digest"]:raise ValueError("Ollama model digest differs from seal")
    cases=load(folder/("real.json" if kind=="real" else "controlled.json"))
    if not cases:
        raise ValueError(f"No {kind} cases in this seal")
    template=(folder/"author_prompt.txt").read_text(encoding="utf-8")
    out=new_dir(out);dump(out/"run_manifest.json",{"scope":"ACTUAL_LOCAL_LLM_RUN","seal_sha":file_sha(folder/"LOCK.json"),
                        "kind":kind,"split":lock["split"],"model":tag,"policy":policy,"cases_sha":sha(cases)})
    # All arms share the model, evidence, context and base decoding settings.
    # JSON mode is part of the grounded structured output intervention.
    def generate(prompt, *, schema=None):
        body={"model":policy["model"],"messages":[{"role":"user","content":prompt}],"stream":False,
              "options":{"temperature":policy["temperature"],"num_predict":policy["max_tokens"],"seed":policy["seed"]}}
        if schema is not None:
            body["format"] = schema
        if "num_ctx" in policy:
            body["options"]["num_ctx"] = policy["num_ctx"]
        req=urllib.request.Request(policy["ollama_url"].rstrip("/")+"/api/chat",data=canonical(body).encode("utf-8"),headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=policy["timeout_seconds"]) as f: r=json.load(f)
        return {"text":r["message"]["content"],"metadata":{k:r.get(k) for k in ("model","done","done_reason","prompt_eval_count","eval_count","total_duration","eval_duration","load_duration")}}
    with (out/"outputs.jsonl").open("w",encoding="utf-8") as f:
        for c in cases:
            schema = response_schema(c) if policy.get("structured_generation") else None
            result=run_four(c,generate,template,policy,
                            generate_structured=lambda prompt: generate(prompt, schema=schema))
            f.write(canonical(result)+"\n");f.flush()
            print(c["case_id"],*[result["versions"][v]["status"] for v in VERSIONS],flush=True)
    if local_tags(policy["ollama_url"],policy["model"])["digest"]!=tag["digest"]:raise ValueError("Model changed during experiment")
    dump(out/"COMPLETED.json",{"count":len(cases),"output_sha":file_sha(out/"outputs.jsonl")})
