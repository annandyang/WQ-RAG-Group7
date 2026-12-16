# WQ-RAG | Llama 3 8B reporting study

Group 7, MIAE10. Version 2.2.1 evaluates a reporting policy on stored outputs from the paper's primary model. See [Alam and Ihsanullah, p. 6](https://doi.org/10.1016/j.jenvman.2026.130753) and [the original model setting](https://github.com/gulzara3/WQ-RAG/blob/a844eeac24de096ee065ec682b517ebb1e2cd82d/wqrag/config.py#L207).

We chose this single-model scope after the earlier comparison. The [prior experiment archive](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.2) remains available. Results here are specific to these drafts and do not demonstrate cross-model performance.

## Run offline with Python 3.11

    cd team_improvement
    python -B -m dev_study.replay_real_split
    python -B -m release.evaluate
    python -B -m release.challenge
    python -B -m unittest discover -s tests
    python -B -m release.policy release/example_case.json release/example_draft.json

## Interpreting the checks

All 144 alert windows and 32 controlled inputs passed after replay of the saved drafts. Earlier failures informed the policy. These figures measure software acceptance on familiar cases. In the [additional challenge](team_improvement/release/challenge.csv), four of twelve cautious sentences were still rejected under both labels with and without a reference. Those variations repeat the same sentences. They are not independent water events.

The test suite also checks that windows remain paired across policies, every group has one representative, the change log matches the decisions, and contextual references remain separate from supported claims.

## Materials

- [Original pipeline](https://github.com/gulzara3/WQ-RAG/tree/a844eeac24de096ee065ec682b517ebb1e2cd82d), [reproduction scripts](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.2/team_reproduction/runner_snapshot) and [local detector data](https://github.com/annandyang/WQ-RAG-Group7/tree/v2.2/team_reproduction/runs/full_reproduction_20261202/results/tables). These remain separate from the reporting code. The upstream package is required for regeneration from raw time series.
- [Window grouping](team_improvement/dev_study/real_split/), [V1 study](team_improvement/test_study/), [deterministic fact layer](team_improvement/guarded_report/) and [Llama policy evaluation](team_improvement/release/).
- [Eight changed decisions](team_improvement/release/results/changes.csv) and [the associated context records](team_improvement/release/results/context.csv).

The public export supports offline analysis. It excludes original prompt contexts, model weights and human annotation sheets. All 144 accepted narratives decline to identify a cause. Acceptance is a software decision and has no regulatory authority.
