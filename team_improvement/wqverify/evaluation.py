"""Independent labels; verifier output never substitutes for human judgments."""
import json, random
from collections import Counter, defaultdict
from pathlib import Path
from .common import *

RELEASED={"AUTO_PASSED","RELEASED"}
def results(folder,kind,run_dir):
    folder=Path(folder); run_dir=Path(run_dir)
    complete=load(run_dir/"COMPLETED.json"); manifest=load(run_dir/"run_manifest.json")
    if manifest["kind"]!=kind or manifest["seal_sha"]!=file_sha(folder/"LOCK.json") or complete["output_sha"]!=file_sha(run_dir/"outputs.jsonl"):
        raise ValueError("Run/lock or output digest mismatch")
    cases=load(folder/("real.json" if kind=="real" else "controlled.json"))
    if sha(cases)!=manifest["cases_sha"]:raise ValueError("Wrong input dataset")
    rr=[json.loads(line) for line in (run_dir/"outputs.jsonl").read_text(encoding="utf-8").splitlines()]
    ix=key_unique(rr,lambda r:r["case_id"])
    if set(ix)!=set(index_cases(cases)) or complete["count"]!=len(cases):raise ValueError("Incomplete/duplicate experiment")
    for r in rr:
        if r["versions"]["facts"]["text"]!=r["versions"]["check"]["text"]:raise ValueError("Shared draft mismatch")
        if len(r["calls"]) not in (2,3) or (len(r["calls"])==3)!=r["repair_attempted"]:raise ValueError("Call budget mismatch")
        if not r["repair_attempted"] and r["versions"]["repair"]["text"]!=r["versions"]["facts"]["text"]:raise ValueError("Repair changed without call")
    return cases,rr

def blind(folder,kind,run_dir,out):
    cases,rr=results(folder,kind,run_dir); ix=index_cases(cases)
    out=new_dir(out); texts={}; mapping=[]
    for r in rr:
        c=ix[r["case_id"]]
        for v in VERSIONS:
            x=r["versions"][v]; text=x["text"]; ident=None
            if text is not None:
                ident=sha([text,r["input_sha"],r["evidence_sha"],r["rule_sha"]])[:24]
                texts[ident]={"text_id":ident,"text":text,"station_id":c["station_id"],"timestamp":c["timestamp"],
                              "observations":c["observations"],"detector":c["detector"],"evidence":c["evidence"],"rules":c["rules"]}
            mapping.append({"case_id":c["case_id"],"station_id":c["station_id"],"version":v,"text_id":ident,"status":x["status"]})
    rng=random.Random(42); seq=list(texts.values());rng.shuffle(seq)
    dump(out/"blind_texts.json",seq)
    dump(out/"PRIVATE_mapping.json",mapping)
    dump(out/"blind_provenance.json",{"lock_sha":file_sha(Path(folder)/"LOCK.json"),"run_sha":file_sha(Path(run_dir)/"outputs.jsonl"),
                                    "text_count":len(seq),"mapping_sha":sha(mapping),"kind":kind})
    if kind=="real":
        # Reviewers jointly establish claim inventory, then independently label same list.
        write_csv(out/"claims_inventory.TEMPLATE.csv",[],["text_id","claim_id","claim_text","claim_type"])
        fields=["text_id","complete","supported_or_justified_uncertainty","reason"]
        write_csv(out/"candidate_review.TEMPLATE.csv",[{"text_id":x["text_id"],"complete":"","supported_or_justified_uncertainty":"","reason":""} for x in seq],fields)
    else:
        oracle={o["pair_id"]:o for o in load(Path(folder)/"oracle.json")}
        lookup={(r["case_id"],r["version"]):r for r in mapping}
        pairs={}; pairmap=[]
        for pid,o in oracle.items():
            for v in VERSIONS:
                a,b=lookup[(pid+"-A",v)],lookup[(pid+"-B",v)]
                # Pair text content dedup (including same context/oracle); don't reveal version or status.
                k=sha([pid,a["text_id"],b["text_id"]])[:24]
                pairs[k]={"blind_pair_id":k,"oracle":o,"A":texts.get(a["text_id"]),"B":texts.get(b["text_id"])}
                pairmap.append({"pair_id":pid,"type":o["type"],"version":v,"blind_pair_id":k,"A_status":a["status"],"B_status":b["status"]})
        pseq=list(pairs.values());rng.shuffle(pseq)
        dump(out/"blind_pairs.json",pseq); dump(out/"PRIVATE_pair_mapping.json",pairmap)
        dump(out/"pair_mapping_sha.json",{"sha":sha(pairmap)})
        write_csv(out/"pair_review.TEMPLATE.csv",[{"blind_pair_id":p["blind_pair_id"],"A_target_met":"","B_target_met":"","relation_met":"","reason":""} for p in pseq],
                  ["blind_pair_id","A_target_met","B_target_met","relation_met","reason"])
    print("Blinded unique candidates:",len(seq),"; give raters only blind_* and review templates, never PRIVATE files")

def claim_templates(blind_dir,inventory,out):
    blind_dir=Path(blind_dir); texts=index_by_text(load(blind_dir/"blind_texts.json"))
    rows=read_csv(inventory); ix=key_unique(rows,lambda r:r["claim_id"])
    if {r["text_id"] for r in rows}!=set(texts):raise ValueError("Every readable candidate needs a complete independently reviewed claim inventory")
    if any(not r["claim_id"].strip() or not r["claim_text"].strip() or not r["claim_type"].strip() for r in rows):raise ValueError("Fill claim IDs, content and type")
    out=new_dir(out); fields=["claim_id","text_id","claim_text","claim_type","label","reason"]
    rr=[dict(r,label="",reason="") for r in rows]
    for name in ("rater_A.csv","rater_B.csv","adjudicated.csv"):write_csv(out/name,rr,fields)
    dump(out/"inventory_lock.json",{"claims_sha":sha(rows),"texts_sha":sha(list(texts.values()))})

def index_by_text(rows):return key_unique(rows,lambda x:x["text_id"])

def label_index(path):
    rows=read_csv(path); ix=key_unique(rows,lambda r:r["claim_id"])
    if any(r["label"] not in LABELS or not r["reason"].strip() for r in rows):raise ValueError("Every human label needs category and reason")
    return ix

def kappa(a,b):
    if set(a)!=set(b):raise ValueError("Raters must label same claim set")
    if not a:return {"n":0,"agreement":None,"kappa":None,"disagreements":0,"rater_A":{},"rater_B":{}}
    for k in a:
        if any(a[k][f]!=b[k][f] for f in ("text_id","claim_text","claim_type")):raise ValueError("Claim identities differ")
    aa=Counter(r["label"] for r in a.values());bb=Counter(r["label"] for r in b.values());n=len(a)
    agree=sum(a[k]["label"]==b[k]["label"] for k in a);po=agree/n;pe=sum(aa[l]*bb[l] for l in LABELS)/n**2
    return {"n":n,"agreement":po,"kappa":None if pe==1 else (po-pe)/(1-pe),"disagreements":n-agree,
            "rater_A":dict(aa),"rater_B":dict(bb)}

def flag(x):
    if x not in ("0","1"):raise ValueError("All judgment flags must be 0 or 1")
    return x=="1"

def ratio(a,b):return a/b if b else None

def evaluate_real(folder,run_dir,blind_dir,a_path,b_path,adj_path,review_path,out):
    cases,rr=results(folder,"real",run_dir); bd=Path(blind_dir)
    bprov=load(bd/"blind_provenance.json")
    if bprov["run_sha"]!=file_sha(Path(run_dir)/"outputs.jsonl"):raise ValueError("Wrong blind run")
    mp=load(bd/"PRIVATE_mapping.json")
    if sha(mp)!=bprov["mapping_sha"]:raise ValueError("Mapping changed")
    a=label_index(a_path);b=label_index(b_path);j=label_index(adj_path)
    agreement=kappa(a,b)
    if set(a)!=set(j) or any(any(a[k][f]!=j[k][f] for f in ("text_id","claim_text","claim_type")) for k in a):raise ValueError("Adjudication inventory mismatch")
    texts=index_by_text(load(bd/"blind_texts.json"))
    if {r["text_id"] for r in a.values()}!=set(texts):raise ValueError("Human claims not covering every unique readable candidate")
    labels=defaultdict(Counter)
    for r in j.values():labels[r["text_id"]][r["label"]]+=1
    reviews=key_unique(read_csv(review_path),lambda r:r["text_id"])
    if set(reviews)!=set(texts):raise ValueError("Candidate reviews must cover every readable candidate")
    for r in reviews.values():
        if not r["reason"].strip():raise ValueError("Completeness/uncertainty rationale required")
        flag(r["complete"]);flag(r["supported_or_justified_uncertainty"])
    mapping={(x["case_id"],x["version"]):x for x in mp}
    def contradictory(t):return bool(t and labels[t]["Contradicted"])
    def usable(t):return bool(t and flag(reviews[t]["complete"]) and flag(reviews[t]["supported_or_justified_uncertainty"]) and not contradictory(t))
    details=[]
    for r in rr:
        cid=r["case_id"]
        for v in VERSIONS:
            row=mapping[cid,v]; init=mapping[cid,"original" if v=="original" else "facts"]["text_id"]
            final=row["text_id"]; released=row["status"] in RELEASED
            relevant=[c for c in r["calls"] if c["kind"]=="original"] if v=="original" else [c for c in r["calls"] if c["kind"]=="initial" or (v=="repair" and c["kind"]=="repair")]
            details.append({"case_id":cid,"station_id":r["station_id"],"version":v,"draft_contradicted":int(contradictory(init)),
               "no_readable_draft":int(init is None),"final_contradicted":int(contradictory(final)),
               "no_readable_final":int(final is None),"released":int(released),"effective":int(released and usable(final)),
               "blocked_contradiction":int(not released and contradictory(final)),"blocked_usable":int(not released and usable(final)),
               "repair_triggered":int(v=="repair" and r["repair_attempted"]),
               "new_contradiction_case":int(v=="repair" and r["repair_attempted"] and not contradictory(init) and contradictory(final)),
               "calls":len(relevant),"seconds":sum(c["seconds"] for c in relevant),
               "input_tokens":sum(c["metadata"].get("prompt_eval_count") or 0 for c in relevant),
               "output_tokens":sum(c["metadata"].get("eval_count") or 0 for c in relevant),
               "token_metadata_complete":int(all(c["metadata"].get("eval_count") is not None and c["metadata"].get("prompt_eval_count") is not None for c in relevant)),
               "supported_claims":labels[final]["Supported"] if final else 0,
               "contradicted_claims":labels[final]["Contradicted"] if final else 0,
               "insufficient_claims":labels[final]["Insufficient"] if final else 0})
    def summarize(rows):
        n=len(rows); count=lambda k:sum(x[k] for x in rows);released=count("released")
        bad=sum(x["released"] and x["final_contradicted"] for x in rows)
        return {"n":n,"draft_contradictions":count("draft_contradicted"),"draft_contradiction_rate":ratio(count("draft_contradicted"),n),
           "no_readable_drafts":count("no_readable_draft"),"no_readable_final":count("no_readable_final"),
           "released":released,"released_contradictions":bad,"released_contradiction_rate":ratio(bad,released),
           "release_coverage":ratio(released,n),"effective_count":count("effective"),"effective_coverage":ratio(count("effective"),n),
           "blocked_contradictions":count("blocked_contradiction"),"blocked_usable":count("blocked_usable"),
           "repair_triggered":count("repair_triggered"),"new_contradiction_cases":count("new_contradiction_case"),
           "supported_claims":count("supported_claims"),"contradicted_claims":count("contradicted_claims"),
           "insufficient_claims":count("insufficient_claims"),"mean_calls":ratio(count("calls"),n),
           "mean_seconds":ratio(count("seconds"),n),"input_tokens":count("input_tokens"),"output_tokens":count("output_tokens"),
           "token_metadata_complete_cases":count("token_metadata_complete")}
    summary=[dict(version=v,station_id=s,**summarize([r for r in details if r["version"]==v and (s=="all" or r["station_id"]==s)])) for v in VERSIONS for s in ("all",*STATIONS)]
    ix={(r["case_id"],r["version"]):r for r in details}
    transitions=[]
    for cid in index_cases(cases):
        f,c,r=[ix[cid,v] for v in ("facts","check","repair")]
        transitions.append({"case_id":cid,"draft_bad":f["draft_contradicted"],"check_blocked":1-c["released"],"repair_released":r["released"],
           "effective_recovered":int(not c["effective"] and r["effective"]),"effective_lost":int(c["effective"] and not r["effective"]),
           "repair_new_contradiction_case":r["new_contradiction_case"]})
    out=new_dir(out)
    dump(out/"agreement.json",agreement)
    write_csv(out/"case_results.csv",details,list(details[0]))
    write_csv(out/"metrics.csv",summary,list(summary[0]))
    write_csv(out/"paired_transitions.csv",transitions,list(transitions[0]))
    dump(out/"evaluation_provenance.json",{"run_sha":bprov["run_sha"],"rater_A":file_sha(a_path),"rater_B":file_sha(b_path),"adjudicated":file_sha(adj_path),"candidate_review":file_sha(review_path)})
    print("Independent human-label analysis saved.")

def evaluate_pairs(folder,run_dir,blind_dir,labels_path,out):
    _,rr=results(folder,"controlled",run_dir);bd=Path(blind_dir)
    if load(bd/"blind_provenance.json")["run_sha"]!=file_sha(Path(run_dir)/"outputs.jsonl"):raise ValueError("Wrong blinded controlled run")
    mp=load(bd/"PRIVATE_pair_mapping.json")
    if sha(mp)!=load(bd/"pair_mapping_sha.json")["sha"]:raise ValueError("Pair mapping changed")
    blinded=key_unique(load(bd/"blind_pairs.json"),lambda r:r["blind_pair_id"])
    ix=key_unique(read_csv(labels_path),lambda r:r["blind_pair_id"])
    if set(ix)!={m["blind_pair_id"] for m in mp}:raise ValueError("Incomplete pair review")
    rows=[]
    for m in mp:
        lab=ix[m["blind_pair_id"]]
        if not lab["reason"].strip():raise ValueError("Pair decision requires rationale")
        present=blinded[m["blind_pair_id"]]
        if any(present[side] is None and flag(lab[side+"_target_met"]) for side in ("A","B")):
            raise ValueError("Missing candidate cannot meet target")
        content=all(flag(lab[k]) for k in ("A_target_met","B_target_met","relation_met"))
        both=m["A_status"] in RELEASED and m["B_status"] in RELEASED
        rows.append(dict(m,content_pass=int(content),both_released=int(both),passed_and_released=int(content and both)))
    summary=[]
    for v in VERSIONS:
        for t in (*TYPES,"all"):
            x=[r for r in rows if r["version"]==v and (t=="all" or r["type"]==t)]
            n=len(x)
            summary.append({"version":v,"type":t,"n_pairs":n,**{k:ratio(sum(r[k] for r in x),n) for k in ("content_pass","both_released","passed_and_released")}})
    out=new_dir(out);write_csv(out/"controlled_pairs.csv",rows,list(rows[0]));write_csv(out/"controlled_metrics.csv",summary,list(summary[0]))
    dump(out/"evaluation_provenance.json",{"human_pair_labels_sha":file_sha(labels_path),"run_sha":file_sha(Path(run_dir)/"outputs.jsonl")})

def plot(real_metrics,out):
    import matplotlib.pyplot as plt
    rows=[r for r in read_csv(real_metrics) if r["station_id"]=="all"];out=new_dir(out)
    for key in ("draft_contradiction_rate","released_contradiction_rate","release_coverage","effective_coverage"):
        fig,ax=plt.subplots(figsize=(7,4))
        values=[float(r[key]) if r[key] else 0 for r in rows]
        bars=ax.bar([r["version"] for r in rows],values)
        for bar,r in zip(bars,rows):
            ax.text(bar.get_x()+bar.get_width()/2,bar.get_height()+.02,"N/A" if not r[key] else f"{float(r[key]):.1%}",ha="center")
        ax.set(title=key.replace("_"," ").title(),ylabel="Proportion",ylim=(0,1.13))
        fig.tight_layout();fig.savefig(out/(key+".png"),dpi=180);plt.close(fig)
