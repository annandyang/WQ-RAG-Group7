import csv
import json
from collections import Counter

from .evaluate import HERE, read
from .policy import assess


def run():
    case = read(HERE / "example_case.json")
    case["evidence"] = [{"source_id": "fixture", "chunk_id": "sample", "text": "Station background."}]
    policy = read(HERE.parent / "test_study/policy.json")
    draft = read(HERE / "example_draft.json")
    with (HERE / "challenge.csv").open(encoding="utf-8") as f:
        sentences = list(csv.DictReader(f))
    for row in sentences:
        for mode in ("uncertain", "insufficient"):
            for cited in (False, True):
                draft["sections"]["confidence"].update(
                    text=row["text"], mode=mode, evidence_ids=["E1"] if cited else []
                )
                result, issues, context = assess(case, json.dumps(draft), policy)
                outcome = "review" if result["review_required"] else "release"
                if outcome == "release":
                    if result["sections"]["confidence"]["citations"] or bool(context) != cited:
                        raise ValueError("Unverified reference attached to a claim or lost from trace")
                yield row["text"], row["expected"], outcome, mode, cited


if __name__ == "__main__":
    scores = Counter()
    for text, expected, outcome, mode, cited in run():
        scores[expected, outcome] += 1
        if expected != outcome and not cited and mode == "uncertain":
            print("Mismatch:", text)
    for (expected, outcome), count in sorted(scores.items()):
        print(f"Expected {expected}, observed {outcome}: {count}")
