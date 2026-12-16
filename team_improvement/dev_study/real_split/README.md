# Reconstruct the test groups

Run from team_improvement with Python 3.11.

    python -B -m dev_study.replay_real_split

[Window records](alert_windows.json) contain station times and frozen scores. [Group assignments](group_manifest.json) include membership, representative, prior exposure and split.

| Station | Detector windows | Alerts | Continuous | Dev groups | Test groups | Test windows |
|---|---:|---:|---:|---:|---:|---:|
| Potomac 01646500 | 838 | 110 | 108 | 2 | 10 | 60 |
| Eagle Creek 03353200 | 493 | 85 | 68 | 2 | 7 | 55 |
| Sacramento 11447650 | 862 | 34 | 34 | 1 | 2 | 17 |
| Clackamas 14211010 | 870 | 20 | 16 | 1 | 2 | 12 |
| Total | 3063 | 249 | 226 | 6 | 21 | 144 |

The 2,814 nonalerts count toward detector evaluation. Of the 249 alerts, 23 contained at least one gap other than 900 seconds. Merge touching or overlapping closed intervals transitively within each station. Reserve previously inspected groups first and fill development quotas chronologically. The largest reconstruction error selects the representative, with the earliest start and smallest index breaking ties. An overlap group is not a confirmed incident.
