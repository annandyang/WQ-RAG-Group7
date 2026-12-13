"""Replay the original frozen real-window split from the repository alone."""

from collections import Counter
from pathlib import Path

from wqverify.common import load, sha
from wqverify.grouping import construct_groups, matches_proposal


def main():
    dev_study = Path(__file__).parent
    data = dev_study / "real_split"
    alerts = load(data / "alert_windows.json")
    manifest = load(data / "group_manifest.json")
    seen = {(row["station_id"].removeprefix("USGS-"), int(row["window_index"]))
            for row in load(dev_study / "seen_windows.json")["windows"]}
    groups, audit, totals = construct_groups(alerts, seen)
    if groups != manifest or not matches_proposal(totals):
        raise ValueError("Replayed membership, representatives or assignment differ from the frozen manifest")
    partition = Counter(row["split"] for row in groups)
    test_groups = [row for row in groups if row["split"] == "test"]
    print(f"{len(alerts)} alerts -> {sum(row['continuous'] for row in audit)} continuous "
          f"-> {len(groups)} groups -> Dev {partition['dev']}, Test {partition['test']}")
    print(f"Frozen canonical manifest SHA-256: {sha(manifest)}")
    print("Test group ID,member count,representative window index")
    for row in test_groups:
        print(f"{row['group_id']},{len(row['members'])},{row['representative']}")


if __name__ == "__main__":
    main()
