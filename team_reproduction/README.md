[Open the Group 7 Llama 3 8B project](https://github.com/annandyang/WQ-RAG-Group7/tree/submission-llama) | [Evaluation and tests](https://github.com/annandyang/WQ-RAG-Group7/tree/submission-llama/team_improvement/release/) | [Window data](https://github.com/annandyang/WQ-RAG-Group7/tree/submission-llama/team_improvement/release/results/)

# Reproduction records

[Local results](runs/full_reproduction_20261202/results/tables/) cover four monitoring stations and four detectors. The second station is Eagle Creek (03353200) as specified by the supplement. The main text names a different site. The local run generated 154 main explanations.

[Data audit](DATA_REPRODUCTION_AUDIT.json) and [source provenance](source_provenance.json) document the inputs. Local directory names in the exported JSON and JSONL logs use the placeholder `<PROJECT_ROOT>` and the alias unicode_reopen_test. Historical hashes describe the original files. Use the [frozen version](https://github.com/annandyang/WQ-RAG-Group7/tree/9dbcbc51b16bc3988ad38cfae030caf3aa9cca87/team_reproduction/) for byte-level checks against historical manifests.

[Runner scripts](runner_snapshot/) include the local data, training and evaluation workflow. A full rerun requires the original corpus, data and runtime. The single-model reporting study uses the saved decisions for offline analysis.
