# WQ-RAG final report: per-window audit

Run from the root of the improvements branch with Python 3.9 or later. No model, network access or extra packages are necessary for this summary.

    python team_improvement/report_audit/summarize.py

[windows.csv](windows.csv) contains all 144 windows from the 21 real test groups. See the [group manifest](../dev_study/real_split/group_manifest.json), [V1 case log](../test_study/results/case_status.csv), [V2 representatives](../guarded_report/real_recheck_20261213.json), [additional windows](../guarded_report/window_recheck_20261213.csv) and [V2.1 replay](../guarded_report/confidence_replay_20261213.json).

## Fields and scope

- Keep case, station and group identifiers as strings. Station time is the local clock recorded in the frozen inputs. A representative is the maximum-error window in a group. The five observations refer to its selected step within each window, rounded to four decimals. Units are degrees Celsius, microsiemens/cm, mg/L, pH units and FNU, respectively. USGS records were processed with the WQ-RAG pipeline. These are derived research data, not incident diagnoses.
- The export joins the 8 pilot, 13 remaining representative and 123 additional saved outputs to the corresponding frozen cases. The original full-precision V2 reports were compared against a fresh offline assembly. The facts_match field records whether the separate batch_checks.audit_report routine found no issues. V2.1 statuses were regenerated with assess_with_clarification on those same drafts. No new generation is involved.
- The query, file, passage and text identifiers are the first 16 hex characters of a SHA-256 hash of UTF-8 text. Passage input is source_id, a vertical bar and chunk_id. The six file and passage keys are in retrieval order. They support equality checks without distributing document excerpts. They do not establish semantic correctness or guarantee anonymity.
- The draft cause, confidence and action fields are measured before the program fills in action text. Final action and final cause refer to the released V2.1 sections. The same-sentence comparison uses the V2 confidence text before clarification. See [mode-dependent checking](../wqverify/verifier.py#L131).
- Counts measure rule compliance and action repetition. These records do not supply verified incident causes. The public script reproduces the tabulation, not end-to-end inference. Raw drafts, full prompt contexts, annotation sheets and weights are excluded.

[Reproduction code](https://github.com/annandyang/WQ-RAG-Group7/tree/reproduction-baseline/team_reproduction/runner_snapshot/) / [Detection and generation results](https://github.com/annandyang/WQ-RAG-Group7/tree/reproduction-baseline/team_reproduction/runs/full_reproduction_20261202/results/) / [Improvement methods](../guarded_report/)
