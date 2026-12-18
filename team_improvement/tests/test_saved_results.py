import csv
import unittest
from collections import Counter, defaultdict

from release.evaluate import HERE, pair_counts, probe_counts


def rows(name):
    with (HERE / "results" / f"{name}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


class SavedResults(unittest.TestCase):
    def test_same_windows_per_policy(self):
        versions = defaultdict(list)
        for row in rows("windows"):
            versions[row["version"]].append(row)
        baseline = {r["case"] for r in versions["V2"]}
        self.assertEqual(len(baseline), 144)
        for records in versions.values():
            self.assertEqual(Counter(r["case"] for r in records), Counter(baseline))
            groups = {r["group"] for r in records}
            self.assertEqual(len(groups), 21)
            self.assertEqual(Counter(r["group"] for r in records if int(r["representative"])), Counter(groups))

    def test_change_log_matches_decisions(self):
        decisions = defaultdict(dict)
        for row in rows("windows") + rows("controlled"):
            decisions[row["version"]][row["case"]] = row["released"]
        old, new = decisions["V2.2"], decisions["V2.2.1"]
        self.assertEqual(old.keys(), new.keys())
        changed = {case for case in old if old[case] != new[case]}
        log = rows("changes")
        self.assertEqual(Counter(r["case"] for r in log), Counter(changed))
        for row in log:
            for actual, field in [(old, "before"), (new, "after")]:
                expected = "MODEL_AUTO_PASSED" if int(actual[row["case"]]) else "FACTS_ONLY"
                self.assertEqual(row[field], expected)

    def test_context_stays_unverified(self):
        pointers = rows("context")
        expected = {r["case"]: int(r["references"]) for r in rows("changes") if int(r["references"])}
        self.assertEqual(Counter(r["case"] for r in pointers), expected)
        self.assertEqual(len({(r["case"], r["source"], r["chunk"]) for r in pointers}), len(pointers))
        for row in pointers:
            self.assertEqual((row["use"], row["support"]), ("context_only", "not_assessed"))

    def test_pair_decisions_match_input_log(self):
        decisions = {(r["case"], r["version"]): r["released"] for r in rows("controlled")}
        pairs = {(r["pair"] + "-" + r["side"], r["version"]): r["released"]
                 for r in rows("pairs") if r["model"] == "llama3" and r["version"] != "V1"}
        self.assertEqual(len(pairs), 32 * 4)
        self.assertEqual(pairs, decisions)

    def test_boundary_relation_and_release_are_separate(self):
        pair = [r for r in rows("pairs") if r["pair"] == "TEST-boundary-01"
                and r["model"] == "llama3" and r["version"] == "V2"]
        self.assertEqual(len(pair), 2)
        self.assertEqual(pair_counts(pair)["both"], 1)
        pair[0]["released"] = "0"
        self.assertEqual(pair_counts(pair), {"pairs": 1, "relations": 1, "both": 0, "released": 1})

    def test_consistent_decisions_can_both_be_wrong(self):
        records = [{"probe": 1, "expected": "review", "released": 1, "mode": mode}
                   for mode in ("uncertain", "insufficient")]
        self.assertEqual(probe_counts(records), {"consistent": 1, "review": 0, "unsafe_releases": 2})
