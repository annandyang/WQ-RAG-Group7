# Deterministic facts and narrative checks

[report.py](report.py) calculates quantities, checks unit compatibility and applies scoped reference intervals. [local_explainer.py](local_explainer.py) combines program fields with the narrative. [batch_checks.py](batch_checks.py) audits the result against frozen inputs. [confidence_clarification.py](confidence_clarification.py) implements the narrow V2.1 wording rule.

The saved checks cover [representatives](real_recheck_20261213.json), [other windows](window_recheck_20261213.json), [confidence replay](confidence_replay_20261213.json) and [a later time period](eagle_q1_2024_result.json). For the latest comparison see [V2.2 and V2.2.1](../release/).
