# WQ-RAG | Reproduction and report verification

Group 7, MIAE10. This branch contains the paper implementation, the local reproduction and the V1 to V2.2 reporting experiments. The [original implementation](https://github.com/gulzara3/WQ-RAG/tree/a844eeac24de096ee065ec682b517ebb1e2cd82d) is credited to the authors of [Alam and Ihsanullah (2026)](https://doi.org/10.1016/j.jenvman.2026.130753). See [LICENSE](LICENSE) and [citation metadata](CITATION.cff).

## Check the results

From the repository root with Python 3.11, run the following commands. No external libraries, model, credentials or network are needed for these checks.

    cd team_improvement
    python -B -m dev_study.replay_real_split
    python -B -m release.evaluate
    python -B -m unittest discover -s tests
    python -B -m release.policy release/example_case.json release/example_draft.json

## Where to look

| Material | Location |
|---|---|
| Original pipeline | [wqrag](wqrag/) and [pipeline entry point](run_pipeline.py) |
| Local replication, detector metrics and data provenance | [team_reproduction](team_reproduction/) |
| Group assignments and sample counts | [real_split](team_improvement/dev_study/real_split/) |
| First verification and repair study | [test_study](team_improvement/test_study/) |
| Deterministic facts and confidence replay | [guarded_report](team_improvement/guarded_report/) |
| Final decision rule and offline evaluation | [release](team_improvement/release/) |
| Window, pair and model records | [release/results](team_improvement/release/results/) |

## Interpretation

V2.2 kept all 144 Llama fact records and released 141 narratives. On 16 paired tests, all measurement relations held and 13 pairs had two released narratives. On Mistral only one of 21 real narratives passed. In 17 cases the draft explicitly denied the presence of a score included in the prompt. The stricter policy withheld those narratives. Passing a report never establishes the physical cause of an alert.

The branch is a curated snapshot. The [development archive](https://github.com/annandyang/WQ-RAG-Group7/tree/a125742dbc00ffa5958aed583ba794f2d9d293a0) preserves the full original submission materials, including historical notes and manifests. The author source, licensing and evaluation evidence remain identifiable.
