from datetime import datetime
from collections import defaultdict
from .common import STATIONS, EXPECTED, finite, key_unique

def timestamp(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))

def continuous(times):
    if len(times)!=96: return False
    try:
        a=[timestamp(t) for t in times]
        return all((y-x).total_seconds()==900 for x,y in zip(a,a[1:]))
    except (TypeError,ValueError): return False

def construct_groups(windows, seen, expected=EXPECTED):
    """Input = ALL alerts from frozen PatchTST, not top-50 explanations."""
    ids=key_unique(windows,lambda w:(w["station_id"],w["window_index"]))
    if any(s not in expected for s,i in ids): raise ValueError("Unexpected station")
    if not seen.issubset(ids): raise ValueError("Seen window missing from candidate pool; verify baseline and index")
    groups=[]; audit=[]; summary=[]
    for sid,(n0,n1,ng,dev_quota) in expected.items():
        ww=[w for w in windows if w["station_id"]==sid]
        good=[]
        for w in ww:
            if not finite(w["score"]): raise ValueError("Nonfinite score")
            ok=continuous(w["times"])
            audit.append({"station_id":sid,"window_index":w["window_index"],"score":w["score"],"continuous":ok,
                          "previously_seen":(sid,w["window_index"]) in seen,
                          "reason":"95 intervals of 900 seconds" if ok else "invalid length/timestamps or non-900-second gap"})
            if ok: good.append(w)
        good.sort(key=lambda w:(timestamp(w["times"][0]),w["window_index"]))
        buckets=[]; end=None
        # Closed sample-time intervals [first,last]. A shared endpoint merges.
        for w in good:
            a,b=timestamp(w["times"][0]),timestamp(w["times"][-1])
            if end is None or a>end:
                buckets.append([]); end=b
            buckets[-1].append(w)
            end=max(end,b)
        sub=[]
        for i,ww0 in enumerate(buckets,1):
            rep=min(ww0,key=lambda w:(-w["score"],timestamp(w["times"][0]),w["window_index"]))
            members=[w["window_index"] for w in ww0]
            sub.append({"group_id":f"{sid}-G{i:03d}","station_id":sid,"start":ww0[0]["times"][0],
                "end":max((w["times"][-1] for w in ww0),key=timestamp),
                "members":members,"representative":rep["window_index"],"score":rep["score"],
                "reason":"maximum reconstruction error; earliest start/index breaks ties",
                "seen_members":[j for j in members if (sid,j) in seen]})
        summary.append({"station_id":sid,"alerts":len(ww),"continuous":len(good),"groups":len(sub),
                        "expected_alerts":n0,"expected_continuous":n1,"expected_groups":ng,"dev_quota":dev_quota})
        must=[g for g in sub if g["seen_members"]]
        if len(must)>dev_quota or len(sub)<dev_quota:
            raise ValueError(f"{sid}: seen groups {len(must)}, available {len(sub)}, Dev quota {dev_quota}; amend protocol")
        dev={g["group_id"] for g in must}
        for g in sub:
            if len(dev)<dev_quota: dev.add(g["group_id"])
        for g in sub: g["split"]="dev" if g["group_id"] in dev else "test"
        groups.extend(sub)
    return groups,audit,summary

def matches_proposal(summary):
    return all((r["alerts"],r["continuous"],r["groups"])==(r["expected_alerts"],r["expected_continuous"],r["expected_groups"]) for r in summary)
