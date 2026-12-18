# WQ-RAG | Llama 3 8B reporting study

Group 7, MIAE10. Version 2.2.1 evaluates a reporting policy on stored outputs from the paper's primary model. See [Alam and Ihsanullah, p. 6](https://doi.org/10.1016/j.jenvman.2026.130753) and [the original model setting](https://github.com/gulzara3/WQ-RAG/blob/a844eeac24de096ee065ec682b517ebb1e2cd82d/wqrag/config.py#L207).

We chose this single-model scope after the earlier comparison. The [earlier study](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.2) remains available. Results here are specific to these drafts and do not demonstrate cross-model performance.

## Repository guide

| Branch | Contents |
|---|---|
| [main](https://github.com/annandyang/WQ-RAG-Group7/tree/main) | Group 7 reporting code, saved decisions and offline tests |
| [original](https://github.com/annandyang/WQ-RAG-Group7/tree/original) | Paper implementation, identical files to [a844eea](https://github.com/annandyang/WQ-RAG-Group7/commit/a844eeac24de096ee065ec682b517ebb1e2cd82d) |
| [reproduction](https://github.com/annandyang/WQ-RAG-Group7/tree/reproduction/team_reproduction) | Group 7 runner scripts and reproduction records |

The first column below links to the historical code for each method. Each snapshot includes the materials available at that stage. The results in the table include later paired evaluations. For a fixed copy of the final study, use [v2.2.1](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.2.1).

## What changed after reproduction

We kept the detector fixed and changed how the system reports an alert. The [four stations](team_improvement/dev_study/real_split/) yielded 249 alerts among 3,063 windows. We excluded 23 alerts with sampling gaps and grouped the remaining 226 by time overlap within each station. Six groups (82 windows) went to development. The 21 test groups contain 144 windows, including their 21 representatives.

| Version | Reporting method | Representatives released | All windows released | Controlled inputs released | Expected relations |
|---|---|---:|---:|---:|---:|
| [v1.0](https://github.com/annandyang/WQ-RAG-Group7/tree/v1.0/team_improvement) | [one repair](team_improvement/test_study/results/machine_results.json) | 2/21 | Unmeasured | 2/32 | 8/16 |
| [v2.0](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.0/team_improvement) | [computed comparisons](team_improvement/guarded_report/) | 21/21 | 143/144 | 31/32 | 16/16 |
| [v2.1](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.1/team_improvement) | [confidence wording](team_improvement/guarded_report/confidence_replay_20261213.json) | 21/21 | 144/144 | 31/32 | 16/16 |
| [v2.2](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.2/team_improvement) | [stricter checks and targeted advice](team_improvement/release/policy.py) | 21/21 | 141/144 | 27/32 | 16/16 |
| [v2.2.1](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.2.1/team_improvement) | [wording and citation handling](team_improvement/release/results/changes.csv) | 21/21 | 144/144 | 32/32 | 16/16 |

A release means the assembled report passed the software checks. All 144 final reports decline to name a cause. We inspected earlier failures and replayed the same V2 drafts under the later policies. V1 used different prompts and tested only the representative windows on real data.

## Check one result

Filter [pairs.csv](team_improvement/release/results/pairs.csv) for `TEST-boundary-01`. We lowered pH from 8.70 to 8.50 while keeping the test interval [7.50, 8.50] fixed. The last V1 drafts said `below` twice and both were withheld. From V2 onward the [comparison code](team_improvement/guarded_report/report.py) returned `above` and `within`. The upper endpoint belongs to the interval. This test checks arithmetic on controlled inputs.

## Run offline with Python 3.11

Start at the root of the default `main` branch. The commands also work from a ZIP of this branch.

    cd team_improvement
    python -B -m dev_study.replay_real_split
    python -B -m release.evaluate
    python -B -m release.challenge
    python -B -m unittest discover -s tests
    python -B -m release.policy release/example_case.json release/example_draft.json

## Interpreting the checks

The evaluation command summarizes saved [window decisions](team_improvement/release/results/windows.csv) and checks the paired data. The challenge command exercises the policy on new wording. In the [additional challenge](team_improvement/release/challenge.csv), four of twelve cautious sentences were still rejected under both labels with and without a reference. Those variations repeat the same sentences. They are not independent water events.

The test suite also checks that windows remain paired across policies, every group has one representative, the change log matches the decisions, and contextual references remain separate from supported claims.

## Materials

- [Original pipeline](https://github.com/gulzara3/WQ-RAG/tree/a844eeac24de096ee065ec682b517ebb1e2cd82d), [reproduction scripts](https://github.com/annandyang/WQ-RAG-Group7/tree/reproduction/team_reproduction/runner_snapshot) and [local detector data](https://github.com/annandyang/WQ-RAG-Group7/tree/reproduction/team_reproduction/runs/full_reproduction_20261202/results/tables). These remain separate from the reporting code. The upstream package is required for regeneration from raw time series.
- [Window grouping](team_improvement/dev_study/real_split/), [V1 study](team_improvement/test_study/), [deterministic fact layer](team_improvement/guarded_report/) and [Llama policy evaluation](team_improvement/release/).
- [Eight changed decisions](team_improvement/release/results/changes.csv) and [the associated context records](team_improvement/release/results/context.csv).

The public export supports offline analysis. It excludes original prompt contexts, model weights and human annotation sheets. The outputs have no regulatory authority.
