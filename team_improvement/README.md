# Reporting experiments

The [project index](../README.md) links to the original pipeline. Run Python commands from this directory.

- [Development](dev_study/) contains the sample split and controlled transformations.
- [V1](test_study/) compares free text, structured drafts, verification and one repair.
- [V2 and V2.1](guarded_report/) assemble factual fields and replay a wording correction.
- [V2.2.1](release/) evaluates selective release, confidence stability and review targets.
- [V2.1 field audit](report_audit/) contains the original 144 records and retrieval overlap checks.

The V1 run locks include the hashes of [wqverify](wqverify/) source files. Replaying that experiment requires the same source bytes. Later reporting policies live in [guarded_report](guarded_report/) and [release](release/).
