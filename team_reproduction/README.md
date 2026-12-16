[Open the Group 7 Llama 3 8B project](https://github.com/annandyang/WQ-RAG-Group7/tree/submission-llama) | [Evaluation and tests](https://github.com/annandyang/WQ-RAG-Group7/tree/submission-llama/team_improvement/release/) | [Window data](https://github.com/annandyang/WQ-RAG-Group7/tree/submission-llama/team_improvement/release/results/)

# Reproduction records

[Local results](runs/full_reproduction_20261202/results/tables/) cover four monitoring stations and four detectors. The second station is Eagle Creek (03353200) as specified by the supplement. The main text names a different site. The local run generated 154 main explanations.

[Data audit](DATA_REPRODUCTION_AUDIT.json) and [source provenance](source_provenance.json) document the inputs. Historical environment logs retain original path values. Use the [frozen version](https://github.com/annandyang/WQ-RAG-Group7/tree/a125742dbc00ffa5958aed583ba794f2d9d293a0/team_reproduction/) for byte-level checks against historical manifests.

The [complete runner](https://github.com/annandyang/WQ-RAG-Group7/tree/a125742dbc00ffa5958aed583ba794f2d9d293a0/team_reproduction/runner_snapshot/) includes the original local-language output tools. For a full rerun, use that complete directory with the recorded dependencies, original corpus, data and weights. This copy uses compact English output summaries. Original scripts and logs are preserved in the frozen version. The archived paper comparison is distinct from the team's single-model evaluation.
