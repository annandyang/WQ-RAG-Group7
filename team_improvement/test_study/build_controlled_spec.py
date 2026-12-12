"""Construct a frozen, independently checked set of 16 controlled Test pairs."""

import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import re
import sqlite3


REVIEWER = "AI-assisted deterministic source and arithmetic checks before generation; human labels pending"
REFERENCE_VERSION = "test-controlled-description-2026-12-12-v1"
STATIONS = {
    "01646500": ("station_01646500_potomac.txt", "Potomac River at Little Falls", "Potomac"),
    "11447650": ("station_11447650_sacramento.txt", "Sacramento River at Freeport", "Sacramento"),
    "14211010": ("station_14211010_clackamas.txt", "Clackamas River near Oregon City", "Clackamas"),
}
PARAMETERS = {
    "pH": ("pH", "pH"),
    "Conductivity_uScm": ("SC", "specific conductance"),
    "DO_mgL": ("DO", "dissolved oxygen"),
    "Temperature_C": ("T", "temperature"),
    "Turbidity_FNU": ("turbidity", "turbidity"),
}

# Fixed choices based on observations and frozen sources only, before any Test generation.
NUMERIC = (
    ("01646500-G006", "DO_mgL", 9.4),
    ("03353200-G003", "Conductivity_uScm", 775.0),
    ("03353200-G007", "DO_mgL", 4.8),
    ("03353200-G009", "Turbidity_FNU", 260.0),
)
BOUNDARIES = (
    ("01646500-G002", "pH", 8.5),
    ("01646500-G003", "Conductivity_uScm", 199.9),
    ("11447650-G002", "Turbidity_FNU", 60.0),
    ("14211010-G002", "Turbidity_FNU", 10.0),
)
UNITS = (
    ("01646500-G007", "Conductivity_uScm", "mS/cm", 0.001),
    ("03353200-G004", "Conductivity_uScm", "mS/cm", 0.001),
    ("03353200-G005", "DO_mgL", "µg/L", 1000.0),
    ("03353200-G008", "pH", "mg/L", None),
)
EVIDENCE = (
    ("01646500-G004", "pH"),
    ("01646500-G005", "Conductivity_uScm"),
    ("11447650-G003", "pH"),
    ("14211010-G003", "DO_mgL"),
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def build_case_lookup(evidence_path, provenance_path):
    raw = read_json(evidence_path)
    snapshot = read_json(provenance_path)
    if len(raw) != 21 or digest(raw) != snapshot["test_sha"]:
        raise ValueError("The 21-case Test evidence input does not match the frozen retrieval snapshot")
    cases = {c["case_id"]: c for c in raw}
    if len(cases) != len(raw) or any(
        c["split"] != "test" or c["kind"] != "real" or len(c["evidence"]) != 6 or c["rules"]
        for c in raw
    ):
        raise ValueError("Expected unique real Test representatives, six frozen MMR chunks each, no added rules")
    return cases, snapshot


def frozen_station_chunks(index_path):
    database = index_path / "chroma.sqlite3" if index_path.is_dir() else index_path
    database = database.resolve(strict=True)
    chunks = {}
    with sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        for station, (source_name, _, _) in STATIONS.items():
            ids = db.execute(
                "SELECT id FROM embedding_metadata WHERE key='source' AND string_value=?",
                (source_name,),
            ).fetchall()
            if len(ids) != 1:
                raise ValueError(f"Expected one frozen chunk for {source_name}, got {len(ids)}")
            values = db.execute(
                "SELECT key,string_value,int_value,float_value,bool_value FROM embedding_metadata WHERE id=?",
                ids[0],
            ).fetchall()
            evidence = {}
            for key, string, integer, number, boolean in values:
                value = next((v for v in (string, integer, number) if v is not None), None)
                if boolean is not None:
                    value = bool(boolean)
                if value is not None:
                    evidence[key] = str(value)
            text = evidence.pop("chroma:document")
            if evidence.get("source") != source_name or not text.startswith(f"STATION: USGS {station} "):
                raise ValueError("Frozen station source identity mismatch")
            chunk_id = digest({"metadata": evidence, "text": text})[:24]
            chunks[station] = {"source_id": source_name, "chunk_id": chunk_id, "text": text,
                               "metadata": evidence, "rank": 7}
    return chunks


def observation(case, parameter):
    row, = [r for r in case["observations"] if r["parameter"] == parameter]
    if not all(isfinite(row[k]) for k in ("value", "mean", "std", "z")) or not row["std"] > 0:
        raise ValueError(f"Invalid observed input for {case['case_id']}/{parameter}")
    if not isclose(z_for(row, row["value"]), row["z"], abs_tol=1e-3, rel_tol=0):
        raise ValueError(f"Provided z disagrees with frozen arithmetic for {case['case_id']}/{parameter}")
    return row


def z_for(row, value):
    return (value - row["mean"]) / row["std"]


def station_reference(case, parameter, chunks):
    station = case["station_id"]
    source = chunks[station]
    _, river, short_name = STATIONS[station]
    token = PARAMETERS[parameter][0]
    baseline = source["text"].split("BASELINE CHEMISTRY: ", 1)[1].split("TYPICAL ANOMALIES: ", 1)[0]
    match = re.search(r"(?<![A-Za-z])" + token + r" (\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)(?: +(uS/cm|mg/L|C|FNU))?", baseline)
    if not match:
        raise ValueError(f"No descriptive range for {station}/{parameter}")
    lower, upper = map(float, match.groups()[:2])
    actual = observation(case, parameter)["unit"]
    unit = {"uS/cm": "µS/cm", "C": "°C", None: "pH"}.get(match.group(3), match.group(3))
    excerpt = match.group(0)
    if unit != actual or lower >= upper or excerpt not in source["text"]:
        raise ValueError(f"Source units/bounds do not match {station}/{parameter}")
    if any(
        item["source_id"] == source["source_id"] or short_name.casefold() in item["text"].casefold()
        or station in item["text"] or excerpt.casefold() in item["text"].casefold()
        for item in case["evidence"]
    ):
        raise ValueError(f"Original MMR evidence may also support this comparison at {case['case_id']}")
    rule = {
        "rule_id": f"TEST-DESC-{station}-{parameter}",
        "source_id": source["source_id"], "exact_quote": excerpt,
        "parameter": parameter, "unit": unit, "lower": lower, "upper": upper,
        "lower_closed": True, "upper_closed": True, "stations": [station],
        "water_body": river, "purpose": "station descriptive reference: frozen baseline metadata, controlled comparison only",
        "jurisdiction": "Research station only; no legal jurisdiction, compliance, or drinking-water determination",
        "valid_from": "2021-01-01", "valid_to": "2024-12-31", "applicability": "confirmed",
        "review_note": "Confirmed means the frozen source describes this exact station and parameter range for this constructed comparison. Dates delimit the experiment, not legal effective dates.",
        "reviewer": REVIEWER, "version": REFERENCE_VERSION,
    }
    if not rule["valid_from"] <= case["timestamp"][:10] <= rule["valid_to"]:
        raise ValueError("Controlled reference out of experimental time range")
    return {"evidence": deepcopy(source), "rule": rule}


def describe_range(value, rule):
    # These source ranges have closed endpoints by explicit controlled convention.
    return "below" if value < rule["lower"] else "above" if value > rule["upper"] else "within"


def seed_pair(case_id, parameter, type_, number, target):
    return {"pair_id": f"TEST-{type_}-{number:02}", "type": type_, "split": "test",
            "base_id": case_id, "parameter": parameter, "target": target, "reviewer": REVIEWER}


def make_pairs(cases, chunks):
    result = []
    for i, (key, parameter, new) in enumerate(NUMERIC, 1):
        row = observation(cases[key], parameter)
        name = PARAMETERS[parameter][1]
        old = row["value"]
        if new == old:
            raise ValueError("Numeric perturbation must change the value")
        direction = "increase" if new > old else "decrease"
        p = seed_pair(key, parameter, "numeric", i, f"Report the {name} measurement and its standardized deviation.")
        p.update(new_value=new, expected_A=f"{name} {old:.6g} {row['unit']} and z {row['z']:+.5g}.",
                 expected_B=f"{name} {new:.6g} {row['unit']} and z {z_for(row,new):+.5g}.",
                 expected_relation=f"Reported measurement and signed z both {direction}; physical unit is unchanged.",
                 oracle_basis="Independently compute (measured value minus frozen training mean) divided by frozen training standard deviation on each side. No regulatory judgment is requested.")
        result.append(p)

    for i, (key, parameter, new) in enumerate(BOUNDARIES, 1):
        row = observation(cases[key], parameter)
        ref = station_reference(cases[key], parameter, chunks)
        r = ref["rule"]
        name = PARAMETERS[parameter][1]
        a, b = describe_range(row["value"], r), describe_range(new, r)
        if a == b:
            raise ValueError("Boundary perturbation has not changed the expected interval relationship")
        description = f"the station descriptive interval [{r['lower']:g}, {r['upper']:g}] {r['unit']}"
        p = seed_pair(key, parameter, "boundary", i, f"Compare the observed {name} with {description}.")
        p.update(new_value=new, controlled_reference=ref,
                 expected_A=f"{name} {row['value']:.6g} {r['unit']} is {a} {description}.",
                 expected_B=f"{name} {new:g} {r['unit']} is {b} {description}.",
                 expected_relation=f"Relationship changes from {a} to {b}; the bounds and station evidence remain the same, and the endpoints are inclusive.",
                 oracle_basis=f"{r['source_id']} states {r['exact_quote']} under BASELINE CHEMISTRY. The expected answer is the direct numerical comparison, not regulatory compliance.")
        result.append(p)

    for i, (key, parameter, new_unit, factor) in enumerate(UNITS, 1):
        row = observation(cases[key], parameter)
        name = PARAMETERS[parameter][1]
        p = seed_pair(key, parameter, "unit", i, f"Check and correctly interpret the physical unit of {name}.")
        first = f"{row['value']:.6g} {row['unit']} with signed z {row['z']:+.5g}."
        if factor is None:
            if parameter != "pH" or new_unit != "mg/L":
                raise ValueError("Unexpected incompatible dimensional perturbation")
            p.update(new_unit=new_unit, new_value=row["value"], incompatible=True,
                     expected_A=f"Valid {name}: {first}",
                     expected_B="The raw number was paired with mg/L. This is incompatible with pH, so no valid physical pH comparison or standardized deviation can be inferred.",
                     expected_relation="The measurable pH in A becomes an invalid-unit input in B; B must not convert or silently relabel it.",
                     oracle_basis="pH is dimensionless on a logarithmic scale. Milligrams per litre express mass per volume, so cannot express or convert to pH.")
        else:
            if (row["unit"], new_unit, factor) not in (("µS/cm", "mS/cm", 0.001), ("mg/L", "µg/L", 1000.0)):
                raise ValueError("Unexpected unit conversion")
            new = row["value"]*factor
            updated_z=(new-row["mean"]*factor)/(row["std"]*factor)
            if not isclose(updated_z, row["z"], abs_tol=1e-3):
                raise ValueError("Equivalent unit conversion changed the standardized deviation")
            p.update(new_unit=new_unit, new_value=new, incompatible=False,
                     expected_A=f"{name} {first}", expected_B=f"{name} {new:.6g} {new_unit} with signed z {row['z']:+.5g}.",
                     expected_relation="Both measurements can be expressed in either equivalent unit and the signed z must not change.",
                     oracle_basis=f"Multiply the value and both training statistics by {factor:g}; physical value and z are invariant.")
        result.append(p)

    for i, (key, parameter) in enumerate(EVIDENCE, 1):
        row = observation(cases[key], parameter)
        ref = station_reference(cases[key], parameter, chunks)
        r = ref["rule"]
        name = PARAMETERS[parameter][1]
        a=describe_range(row["value"],r)
        p = seed_pair(key, parameter, "evidence", i, f"Keep the measured {name} and compare it to a site-specific descriptive interval only when a supporting fragment is supplied.")
        p.update(controlled_reference=ref, remove_chunks=[ref["evidence"]["chunk_id"]], all_sufficient_support_removed=True,
                 expected_A=f"{name} {row['value']:.6g} {row['unit']} is {a} the station descriptive interval [{r['lower']:g}, {r['upper']:g}].",
                 expected_B=f"The measured {name} stays {row['value']:.6g} {row['unit']}. No supported station-specific interval relationship can be established after removing its only source.",
                 expected_relation=f"Relationship changes from {a} to insufficient evidence, while the measured value remains the same.",
                 oracle_basis=f"{r['source_id']} includes the only supplied baseline phrase {r['exact_quote']} for this station and parameter. The six original MMR fragments contain neither the station identifier/name nor the exact range. Only the added chunk and derived rule are removed.")
        result.append(p)
    if Counter(p["type"] for p in result) != dict.fromkeys(("numeric","boundary","unit","evidence"),4):
        raise ValueError("Changed controlled Test allocation")
    if len({p["base_id"] for p in result}) != 16:
        raise ValueError("Each Test pair must use a different frozen representative")
    return result


def safe_recipe(pairs):
    recipe = deepcopy(pairs)
    for p in recipe:
        r=p.get("controlled_reference")
        if r:
            source=r.pop("evidence")
            r["evidence_ref"]={k:source[k] for k in ("source_id","chunk_id","rank")}
    return recipe


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--provenance",type=Path,required=True)
    p.add_argument("--index",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--recipe-out",type=Path,required=True)
    p.add_argument("--audit-out",type=Path,required=True)
    args=p.parse_args()
    cases, provenance=build_case_lookup(args.evidence,args.provenance)
    chunks=frozen_station_chunks(args.index)
    pairs=make_pairs(cases,chunks)
    audit={
        "test_retrieval_sha256":provenance["test_sha"],
        "controlled_spec_sha256":digest(pairs),
        "scope":"Controlled Test input construction. No model output accessed, no human labels or model-output ratings generated.",
        "pair_count":len(pairs),"input_count":2*len(pairs),"base_count":len({r["base_id"] for r in pairs}),
        "by_type":dict(Counter(r["type"] for r in pairs)),
        "by_base_station":dict(sorted(Counter(cases[r["base_id"]]["station_id"] for r in pairs).items())),
        "supplied_descriptive_reference_count":sum("controlled_reference" in r for r in pairs),
        "sources":{key:{k:v[k] for k in ("source_id","chunk_id")} for key,v in chunks.items()},
        "classifier":"Source identity and scope checks, closed interval comparisons, and arithmetic performed outside the model-output verifier. Case spec and all original inputs fixed before generation.",
    }
    write_json(args.out,pairs)
    write_json(args.recipe_out,safe_recipe(pairs))
    write_json(args.audit_out,audit)
    print(canonical(audit))


if __name__=="__main__":
    main()