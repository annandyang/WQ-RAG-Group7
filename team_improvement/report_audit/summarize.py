"""Recalculate final-report counts from the public, per-window export (Python 3.9+)."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASSED = "MODEL_AUTO_PASSED"


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(row)
    if len({r["case_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate case")
    if any(sum(int(r["representative"]) for r in g) != 1 for g in groups.values()):
        raise ValueError("Each group must have one representative")
    if any(len(r["passage_ids"].split()) != 6 for r in rows):
        raise ValueError("Expected six retrievals per window")
    sentence = "Further evidence is needed to determine the confidence level."
    phrase_id = hashlib.sha256(sentence.encode()).hexdigest()[:16]
    modes = Counter((r["confidence_mode"], r["v2"]) for r in rows
                    if r["confidence_id"] == phrase_id)
    result = {
        "windows": len(rows),
        "groups": len(groups),
        "fact_checks_passed": sum(int(r["facts_match"]) for r in rows),
        "v2_passed": sum(r["v2"] == PASSED for r in rows),
        "v2_whole_groups_passed": sum(all(r["v2"] == PASSED for r in g)
                                      for g in groups.values()),
        "v21_passed": sum(r["v21"] == PASSED for r in rows),
        "changed": [r["case_id"] for r in rows if r["clarified"] == "1"],
        "retrieval_slots": sum(len(r["passage_ids"].split()) for r in rows),
        "distinct": {k: len({v for r in rows for v in r[k].split()})
                     for k in ("query_id", "passage_ids", "file_ids", "cause_mode",
                               "cause_id", "draft_action", "final_action", "final_cause")},
        "same_sentence": {" / ".join(k): n for k, n in sorted(modes.items())},
    }
    return result


if __name__ == "__main__":
    with (HERE / "windows.csv").open(encoding="utf-8-sig", newline="") as f:
        print(json.dumps(summarize(list(csv.DictReader(f))), indent=2))
