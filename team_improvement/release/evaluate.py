import csv
import json
from collections import Counter
from itertools import groupby
from math import isclose
from operator import itemgetter
from pathlib import Path

from guarded_report.batch_checks import audit_report
from guarded_report.confidence_clarification import assess_with_clarification
from guarded_report.local_explainer import assess_narrative
from guarded_report.report import build_report
from wqverify.verifier import parse

from .policy import evaluate, evaluate_v22

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def lines(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]


def save(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        if not rows:
            return
        writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def compare(case, raw, policy):
    for version, assess in (("V2", assess_narrative), ("V2.1", assess_with_clarification)):
        state, issues, *_ = assess(case, raw, policy)
        yield version, build_report(case, state, policy=policy), issues
    for version, check in (("V2.2", evaluate_v22), ("V2.2.1", evaluate)):
        report, issues = check(case, raw, policy)
        yield version, report, issues


def probes():
    case = read(HERE / "example_case.json")
    draft = read(HERE / "example_draft.json")
    policy = read(HERE.parent / "test_study/policy.json")
    with (HERE / "probes.csv").open(encoding="utf-8") as stream:
        for index, row in enumerate(csv.DictReader(stream)):
            if row["split"] != "test":
                continue
            for mode in ("uncertain", "insufficient"):
                draft["sections"]["confidence"].update(mode=mode, text=row["text"])
                for version, report, _ in compare(case, json.dumps(draft), policy):
                    yield dict(probe=index, expected=row["expected"], mode=mode, version=version,
                               released=int(not report["review_required"]))


def decision(model, case, version, report, issues):
    faults = audit_report(case, report)
    if faults:
        raise ValueError((case["case_id"], faults))
    sections = report["sections"] or {}
    return dict(model=model, case=case["case_id"], version=version,
                released=int(not report["review_required"]), facts=1,
                cause=sections.get("cause", {}).get("mode", ""),
                action=sections.get("actions", {}).get("text", ""),
                issues=" ".join(sorted({i["code"] for i in issues})))


def pair_row(spec, case, model, version, passed, obs):
    param = spec["parameter"]
    src = next(x for x in case["observations"] if x["parameter"] == param)
    ref = next((r for r in case["rules"] if r["parameter"] == param), {})
    if version == "V1":
        x = next(o for o in obs if o["p"] == param)
        val, unit, z = x["v"], x["u"], x["z"]
        rel = x["refs"][0]["relation"]
    else:
        x = next(o for o in obs if o["parameter"] == param)
        val, unit, z = x["value"], x["unit"], x["z"]
        rel = x["references"][0]["relation"] if x["references"] else "insufficient"
    return dict(model=model, version=version, pair=spec["pair_id"], kind=spec["type"],
                parameter=param, side=case["side"], released=int(passed),
                original=src["value"], original_unit=src["unit"], mean=src["mean"], sd=src["std"],
                invalid=int(src.get("unit_invalid", False)), lower=ref.get("lower"),
                upper=ref.get("upper"), value=val, unit=unit, z=z, status=x["unit_status"], relation=rel)


def controlled(cases, specs, drafts, model, policy, legacy=None):
    index = {s["pair_id"]: s for s in specs}
    if len(cases) != 2 * len(index) or len(cases) != len(drafts):
        raise ValueError("Incomplete controlled run")
    details, decisions = [], []
    for case, packet in zip(cases, drafts):
        if packet["case_id"] != case["case_id"] or packet["done_reason"] != "stop":
            raise ValueError(packet["case_id"])
        spec = index[case["pair_id"]]
        if legacy:
            state = legacy[case["case_id"]]["versions"]["repair"]
            details.append(pair_row(spec, case, model, "V1", state["status"] == "AUTO_PASSED",
                                    parse(state["text"])["obs"]))
        for ver, rep, issues in compare(case, packet["raw"], policy):
            decisions.append(decision(model, case, ver, rep, issues))
            details.append(pair_row(spec, case, model, ver, not rep["review_required"], rep["observations"]))
    return details, decisions


def measured(row):
    if row["unit"] != row["original_unit"] or not isclose(float(row["value"]), float(row["original"]), abs_tol=0.0005):
        return False
    if int(row["invalid"]):
        return row["status"] == "incompatible" and not row["z"] and row["relation"] == "insufficient"
    z = (float(row["original"]) - float(row["mean"])) / float(row["sd"])
    return row["status"] == "ok" and isclose(z, float(row["z"]), abs_tol=0.005)


def side(row):
    if row["lower"] == "" and row["upper"] == "":
        return "insufficient"
    value = float(row["original"])
    if row["lower"] != "" and value < float(row["lower"]):
        return "below"
    if row["upper"] != "" and value > float(row["upper"]):
        return "above"
    return "within"


def relation(a, b):
    if not (measured(a) and measured(b)):
        return False
    if a["kind"] == "numeric":
        diff = float(b["value"]) - float(a["value"])
        return a["unit"] == b["unit"] and diff * (float(b["z"]) - float(a["z"])) > 0
    if a["kind"] == "unit":
        if int(b["invalid"]):
            return a["unit"] != b["unit"] and a["value"] == b["value"]
        scale = {"µS/cm": 1, "mS/cm": 1000, "mg/L": 1, "µg/L": 0.001}
        return (a["unit"] != b["unit"] and isclose(float(a["z"]), float(b["z"]), abs_tol=0.005)
                and isclose(float(a["value"]) * scale[a["unit"]], float(b["value"]) * scale[b["unit"]]))
    before, after = side(a), side(b)
    if (a["relation"], b["relation"]) != (before, after):
        return False
    if a["kind"] == "boundary":
        return (a["lower"], a["upper"]) == (b["lower"], b["upper"]) and before != after
    if a["kind"] == "evidence":
        return (before != "insufficient" and after == "insufficient"
                and a["value"] == b["value"] and a["unit"] == b["unit"])
    raise ValueError(a["kind"])


def groups(data, *keys):
    def key(row):
        return tuple(row[field] for field in keys)

    for values, members in groupby(sorted(data, key=key), key):
        yield values, list(members)


def pair_counts(records):
    counts = Counter()
    for _, pair in groups(records, "pair"):
        a, b = sorted(pair, key=itemgetter("side"))
        if (a["side"], b["side"]) != ("A", "B"):
            raise ValueError(a["pair"])
        valid = relation(a, b)
        both = a["released"] == b["released"] == "1"
        counts["pairs"] += 1
        counts["relations"] += valid
        counts["both"] += int(valid and both)
        counts["released"] += int(a["released"]) + int(b["released"])
    return dict(counts)


def probe_counts(records):
    counts = Counter()
    for _, (a, b) in groups(records, "probe"):
        consistent = a["released"] == b["released"]
        expected = a["expected"]
        counts["consistent"] += consistent
        counts[expected] += consistent and int(a["released"]) == (expected == "release")
        released = int(a["released"]) + int(b["released"])
        counts["unsafe_releases"] += released if expected == "review" else 0
    return dict(counts)


def summarize(folder):
    def rows(name):
        with (folder / name).open(encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    for key, records in groups(rows("pairs.csv"), "model", "version"):
        print(*key, pair_counts(records))

    for key, records in groups(rows("windows.csv"), "model", "version"):
        accepted = [r for r in records if r["released"] == "1"]
        full = sum(all(r["released"] == "1" for r in members)
                   for _, members in groups(records, "group"))
        reps = [r for r in records if int(r["representative"])]
        complete = full if len(reps) < len(records) else "unmeasured"
        print(*key, len(accepted), "/", len(records), "complete", complete,
              "representatives", sum(int(r["released"]) for r in reps), "/", len(reps), "actions",
              len({r["action"] for r in accepted}), "causes", dict(Counter(r["cause"] for r in accepted)))
    for key, records in groups(rows("availability.csv"), "model"):
        fields = ["draft_denies_score", "V2_denial_released", "V2.1_denial_released", "V2.2_denial_released", "V2.2.1_denial_released"]
        print(*key, {f: sum(int(r[f]) for r in records) for f in fields})
    for key, records in groups(list(probes()), "version"):
        print(*key, probe_counts(records))


if __name__ == "__main__":
    summarize(HERE / "results")
