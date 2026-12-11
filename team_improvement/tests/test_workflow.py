import json, unittest, copy, tempfile
from datetime import datetime,timedelta
from pathlib import Path
from wqverify.common import PARAMS,sha
from wqverify.grouping import continuous, construct_groups,matches_proposal
from wqverify.facts import *
from wqverify.verifier import verify
from wqverify.pipeline import run_four
from wqverify.controlled import build_pairs
from wqverify.evaluation import kappa, ratio
POL={"value_atol":.0005,"z_atol":.005,"score_atol":.0005}
TEMPLATE="Baseline anomaly:\n{anomaly_context}\nEvidence:\n{retrieved_context}"
def case():
    data=[(18,17,1),(410,400,10),(8,7,1),(7.5,7,.25),(5,4,.5)]
    c={"case_id":"DEMO-01","kind":"demo","station_id":"DEMO","split":"dev","timestamp":"2024-01-01T00:00:00",
       "observations":[{"parameter":p,"unit":u,"value":v,"mean":m,"std":s,"z":(v-m)/s} for (p,u),(v,m,s) in zip(PARAMS.items(),data)],
       "detector":{"score":.03,"threshold":.01,"severity":.4},
       "evidence":[{"source_id":"DEMO_DOCUMENT","chunk_id":"D1","text":"Synthetic laboratory reference only: pH from 6.5 to 8.5 inclusive."}],
       "rules":[{"rule_id":"DEMO_RANGE","parameter":"pH","unit":"pH","lower":6.5,"upper":8.5,
                 "lower_closed":True,"upper_closed":True,"source_id":"DEMO_DOCUMENT","chunk_id":"D1",
                 "stations":["DEMO"],"water_body":"fictional lab sample","purpose":"unit test","jurisdiction":"fictional",
                 "valid_from":"2020-01-01","valid_to":"2030-01-01","applicability":"confirmed",
                 "exact_quote":"pH from 6.5 to 8.5 inclusive","review_note":"Not a real legal standard","reviewer":"test fixture","version":"demo"}]}
    return c
def report(c):
    d={"station":c["station_id"],"time":c["timestamp"],"detector":copy.deepcopy(c["detector"]),"obs":[],
       "sections":{"cause":{"mode":"insufficient","text":"Insufficient evidence to identify a cause.","citations":[]},
                   "severity":{"mode":"statistical" if c["detector"]["score"] is not None else "insufficient","text":"Statistical anomaly signal only." if c["detector"]["score"] is not None else "Detector score unavailable.","citations":[]},
                   "regulatory":{"mode":"reference_only" if any(r["applicability"]=="confirmed" for r in c["rules"]) else "insufficient",
                                 "text":"Reference interpretation requires scope review." if c["rules"] else "No applicable reference available.","citations":[]},
                   "actions":{"mode":"recommendation","text":"Inspect calibration records and request field samples.","citations":[]},
                   "confidence":{"mode":"uncertain","text":"Additional field evidence is needed.","citations":[]}}}
    for x in c["observations"]:
        rr=applicable(c,x["parameter"]) if not x.get("unit_invalid") else []
        refs=[{"id":r["rule_id"],"source":r["source_id"],"chunk":r["chunk_id"],"relation":compare_interval(convert(x["value"],x["unit"],r["unit"]),r)} for r in rr]
        d["obs"].append({"p":x["parameter"],"v":x["value"],"u":x["unit"],"z":x["z"],
            "unit_status":"incompatible" if x.get("unit_invalid") else "ok",
            "refs":refs or [{"id":None,"source":None,"chunk":None,"relation":"insufficient"}]})
    return d
def issues(d,c):return {i["code"] for i in verify(json.dumps(d),c,POL)}
def invoke_sequence(*texts):
    it=iter(texts)
    def f(prompt):
        t=next(it)
        if isinstance(t,Exception):raise t
        return {"text":t,"metadata":{}}
    return f
def enc(x):return json.dumps(x)
def spec(typ,**kw):
    return dict(pair_id="DEMO-"+typ,type=typ,base_id="DEMO-01",split="dev",parameter="pH",target="synthetic target",
         expected_A="independent fixture expectation",expected_B="independent fixture expectation",
         expected_relation="test relation",oracle_basis="manual test fixture",reviewer="test fixture",**kw)
class WorkflowTests(unittest.TestCase):
    def test_development_real_only_with_explicit_empty_spec(self):
        from wqverify.protocol import build_split_pairs
        self.assertEqual(build_split_pairs([], [], "dev", real_only=True), ([], []))
        with self.assertRaisesRegex(ValueError, "development"):
            build_split_pairs([], [], "test", real_only=True)
        with self.assertRaisesRegex(ValueError, "empty"):
            build_split_pairs([], [{"split": "dev"}], "dev", real_only=True)
        with self.assertRaisesRegex(ValueError, "count"):
            build_split_pairs([], [], "dev")
    def test_dev_descriptive_reference_isolated_from_real_and_test(self):
        c = case()
        c["kind"] = "real"
        rule = c["rules"].pop()
        c["evidence"].clear()
        rule.update(rule_id="SITE_REFERENCE", source_id="station_notes.txt", purpose="station descriptive reference")
        rule.pop("chunk_id")
        evidence = {"source_id":"station_notes.txt","chunk_id":"C1","text":rule["exact_quote"]}
        row = spec("boundary", new_value=9.0, dev_reference={"evidence":evidence,"rule":rule})
        paired, _ = build_pairs([c], [row], formal=False)
        self.assertEqual([x["rules"][0]["chunk_id"] for x in paired], ["C1", "C1"])
        self.assertEqual(c["rules"], [])
        self.assertEqual(c["evidence"], [])
        c["split"] = row["split"] = "test"
        with self.assertRaisesRegex(ValueError, "development"):
            build_pairs([c], [row], formal=False)
    def test_verify_accepts_only_a_narrow_json_wrapper(self):
        c = case()
        payload = enc(report(c))
        wrapped = "Here is the corrected JSON object:\n\n```json\n" + payload + "\n```"
        self.assertFalse(verify(wrapped, c, POL))
        self.assertEqual(verify(wrapped + "\nThis station has definitely violated a rule.", c, POL)[0]["code"], "JSON_PARSE")
        self.assertEqual(verify('```json\n{"x": 1, "x": 2}\n```', c, POL)[0]["code"], "JSON_PARSE")
    def test_valid(self):
        c=case();validate_case(c);self.assertFalse(issues(report(c),c))
    def test_ph_counterexample(self):
        c=case();d=report(c);d["obs"][3]["refs"][0]["relation"]="above"
        self.assertIn("INTERVAL",issues(d,c))
    def test_number(self):
        c=case();d=report(c);d["obs"][3]["v"]=9.5
        self.assertIn("VALUE",issues(d,c))
    def test_z(self):
        c=case();d=report(c);d["obs"][3]["z"]=5
        self.assertIn("Z",issues(d,c))
    def test_unit(self):
        c=case();d=report(c);d["obs"][3]["u"]="mg/L"
        self.assertIn("UNIT_OR_VALUE",issues(d,c))
    def test_equivalent_units(self):
        c=case();d=report(c);d["obs"][2].update(v=8000,u="ug/L")
        self.assertFalse(issues(d,c))
    def test_boundaries(self):
        r=case()["rules"][0]
        self.assertEqual(compare_interval(6.5,r),"within");self.assertEqual(compare_interval(8.5,r),"within")
        r["upper_closed"]=False;self.assertEqual(compare_interval(8.5,r),"above")
        r["lower_closed"]=False;self.assertEqual(compare_interval(6.5,r),"below")
    def test_missing_fact(self):
        c=case();d=report(c);d["obs"].pop(3)
        self.assertIn("MISSING_OBSERVATION",issues(d,c))
    def test_detector_mismatch(self):
        c=case();d=report(c);d["detector"]["severity"]=1
        self.assertIn("DETECTOR_VALUE",issues(d,c))
    def test_fake_reference(self):
        c=case();d=report(c);d["obs"][3]["refs"][0]["chunk"]="BAD"
        self.assertIn("CITATION",issues(d,c))
    def test_unsupported_reference(self):
        c=case();d=report(c);c["rules"]=[];c["evidence"]=[]
        self.assertIn("UNSUPPORTED_CERTAINTY",issues(d,c))
        self.assertFalse(issues(report(c),c))
    def test_unparsed_prose(self):
        c=case();d=report(c);d["sections"]["cause"]["text"]="Industry caused the issue at pH 9."
        self.assertIn("UNPARSED_KEY_PROSE",issues(d,c))
    def test_invalid_json(self):
        c=case()
        for t in ("{}",'{"x":1,"x":2}',"not JSON","null",'{"x":NaN}'):
            self.assertTrue(verify(t,c,POL))
    def test_malformed_types(self):
        c=case();d=report(c);d["obs"][3]["u"]=[];d["sections"]["cause"]["citations"]=[[[1],2]]
        self.assertTrue(issues(d,c))
    def test_shared_and_budget(self):
        c=case();good=report(c);bad=copy.deepcopy(good);bad["obs"][3]["refs"][0]["relation"]="above"
        r=run_four(c,invoke_sequence("SCRIPTED BASELINE",enc(bad),enc(good)),TEMPLATE,POL)
        self.assertEqual(r["versions"]["facts"]["text"],r["versions"]["check"]["text"])
        self.assertEqual(len(r["calls"]),3)
        self.assertEqual(r["versions"]["check"]["status"],"NEEDS_REVIEW")
        self.assertEqual(r["versions"]["repair"]["status"],"AUTO_PASSED")
    def test_no_repair_when_passed(self):
        c=case();good=enc(report(c));r=run_four(c,invoke_sequence("baseline",good),TEMPLATE,POL)
        self.assertEqual(len(r["calls"]),2);self.assertFalse(r["repair_attempted"])
    def test_new_error_after_repair(self):
        c=case();bad=report(c);bad["obs"][3]["refs"][0]["relation"]="above"
        changed=report(c);changed["obs"][0]["v"]=100
        r=run_four(c,invoke_sequence("baseline",enc(bad),enc(changed)),TEMPLATE,POL)
        self.assertEqual(r["versions"]["repair"]["status"],"NEEDS_REVIEW")
        self.assertIn("VALUE",{x["code"] for x in r["final_issues"]})
    def test_generation_failure(self):
        c=case();r=run_four(c,invoke_sequence("baseline",RuntimeError("offline")),TEMPLATE,POL)
        self.assertEqual(r["versions"]["repair"]["status"],"FAILED");self.assertEqual(len(r["calls"]),2)
    def test_format_repair_budget(self):
        c=case();r=run_four(c,invoke_sequence("baseline","invalid json",RuntimeError("repair failed")),TEMPLATE,POL)
        self.assertEqual(r["versions"]["repair"]["status"],"FAILED");self.assertEqual(len(r["calls"]),3)
    def test_continuity(self):
        t=datetime(2024,1,1);ts=[str(t+timedelta(minutes=15*i)) for i in range(96)]
        self.assertTrue(continuous(ts));ts[-1]=str(t+timedelta(minutes=15*96));self.assertFalse(continuous(ts))
    def test_group_transitive_tie(self):
        t=datetime(2024,1,1);w=[]
        for idx,offset,score in [(0,0,2),(1,72,3),(2,144,3),(3,300,1)]:
            w.append({"station_id":"S","window_index":idx,"score":score,"times":[str(t+timedelta(minutes=15*(offset+i))) for i in range(96)]})
        g,a,s=construct_groups(w,{("S",0)},{"S":(4,4,2,1)})
        self.assertTrue(matches_proposal(s));self.assertEqual(g[0]["members"],[0,1,2]);self.assertEqual(g[0]["representative"],1)
        self.assertEqual(g[0]["split"],"dev");self.assertEqual(g[1]["split"],"test")
        with self.assertRaises(ValueError):construct_groups(w,{("S",0),("S",3)},{"S":(4,4,2,1)})
    def test_pair_numeric(self):
        c=case();cc,oo=build_pairs([c],[spec("numeric",new_value=7.8)],formal=False)
        self.assertEqual(cc[1]["observations"][3]["z"],(7.8-7)/.25)
        self.assertTrue(all(x["detector"]["score"] is None for x in cc))
        self.assertEqual(cc[0]["observations"][0],cc[1]["observations"][0])
    def test_pair_boundary(self):
        c=case();cc,_=build_pairs([c],[spec("boundary",new_value=9.2)],formal=False)
        self.assertEqual(report(cc[1])["obs"][3]["refs"][0]["relation"],"above")
    def test_pair_equivalent(self):
        c=case();s=spec("unit",new_value=8000,new_unit="ug/L");s["parameter"]="DO_mgL"
        cc,_=build_pairs([c],[s],formal=False)
        self.assertEqual(cc[1]["observations"][2]["mean"],7000)
        self.assertFalse(issues(report(cc[1]),cc[1]))
    def test_pair_incompatible(self):
        c=case();cc,_=build_pairs([c],[spec("unit",new_value=7.5,new_unit="mg/L",incompatible=True)],formal=False)
        self.assertTrue(cc[1]["observations"][3]["unit_invalid"])
        self.assertIsNone(cc[1]["observations"][3]["z"])
        self.assertFalse(issues(report(cc[1]),cc[1]))
    def test_pair_evidence(self):
        c=case();cc,_=build_pairs([c],[spec("evidence",remove_chunks=["D1"],all_sufficient_support_removed=True)],formal=False)
        self.assertFalse(cc[1]["rules"]);self.assertFalse(cc[1]["evidence"])
        self.assertFalse(issues(report(cc[1]),cc[1]))
    def test_pair_split(self):
        c=case();s=spec("numeric",new_value=7.8);s["split"]="test"
        with self.assertRaises(ValueError):build_pairs([c],[s],formal=False)
    def test_no_release_na(self):self.assertIsNone(ratio(0,0))
    def test_kappa(self):
        a={str(i):{"text_id":"T","claim_text":str(i),"claim_type":"numeric","label":v} for i,v in enumerate(["Supported","Contradicted","Insufficient"])}
        self.assertEqual(kappa(a,a)["kappa"],1)
if __name__=="__main__":unittest.main()
