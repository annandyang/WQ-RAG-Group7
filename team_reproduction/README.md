# Local reproduction archive

The [runner snapshot](runner_snapshot/) preserves the study scripts. [Result tables](runs/full_reproduction_20261202/results/tables/) and [figures](runs/full_reproduction_20261202/results/figures/) record four stations and four detectors. See the [data audit](DATA_REPRODUCTION_AUDIT.json), [Eagle Creek series audit](EAGLE_TIMESERIES_AUDIT.json) and [source provenance](source_provenance.json).

USGS sites 01646500, 03353200, 11447650 and 14211010 were queried for 2021–2024. The second site is Eagle Creek in the supplement. Its identity differs from White River in the main article. The local sample yielded 154 generated explanations.

The original scripts use machine-specific paths and include historical log messages. To regenerate inference, provision the upstream dependencies and station records, the source corpus, model weights and local Ollama. Review the environment paths and runner settings before execution. The snapshot does not distribute all original raw inputs or checkpoints. Use [the offline audit](../team_improvement/release/) to check the published counts without inference.
