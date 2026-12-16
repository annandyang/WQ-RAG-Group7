# Confidence and action checks (V2.2)

From team_improvement on Python 3.11, run the following commands. No model or network access is needed.

    python -B -m release.evaluate
    python -B -m release.policy release/example_case.json release/example_draft.json
    python -B -m unittest discover -s tests

## Decision rule

The program keeps the checked readings when it withholds a narrative. It accepts a narrow class of abstentions. The cause must use the abstention supplied by the prompt. Cited confidence claims, hypotheses and conflicting or unfamiliar text require review. A full-statement grammar accepts a limited set of requests for further evidence under either confidence label. The code then records insufficient confidence, checks the report again and independently audits its fields. This is a restricted text policy without a semantic entailment model.

The follow-up names the channel with the largest absolute standardized deviation at the selected time and its sign. Ties retain all matching channels. Invalid units have priority. This rule ranks review targets. It does not attribute detector error to a channel or infer a cause.

## Data and interpretation

- [pairs.csv](results/pairs.csv) records the targeted fields before and after transformation. The two dev runs each reuse four pairs. For the 16 test pairs, V1 uses the final repair draft even if withheld. V2 onward use the fact record available to the reviewer. The comparison routine checks the closed intervals used in this study. The application also handles open bounds.
- [controlled.csv](results/controlled.csv) contains model-specific decisions on the 32 inputs. A relation can hold when a narrative is withheld. The output named both requires a valid relation and two released narratives.
- [windows.csv](results/windows.csv) contains the 144 Llama windows and 21 Mistral representatives under each policy. Complete groups are measured only for Llama.
- [availability.csv](results/availability.csv) records an exploratory exact-phrase check for a denial of detector score availability in the confidence field. The score was supplied in all real prompts.
- [runs.csv](results/runs.csv) records the 85 new local calls, elapsed request times and digests. The 144 Llama drafts were reused. No model was rerun between policies.
- [probes.csv](probes.csv) contains four development sentences and 20 evaluation sentences, each tested under two labels with the same uncited abstention. The fixture uses a development reading with retrieval removed. These are visible software tests. They cannot measure field error rates.

## Local generation

The following commands use the original sealed inputs, archived drafts and local Ollama service. Use a new output directory for each run.

    python -m release.generate SEAL DRAFTS
    python -m release.export SEAL ARCHIVE DRAFTS OUTPUT

SEAL points to test_seal_v1 next to test_controlled_v1, dev_seal_v4 and the two guarded_prompt_controlled_v* folders. ARCHIVE contains real_pilot, real_remaining, other_windows_frozen and other_windows_run. Model requests use the same frozen prompt, temperature 0.1 and seed 42. The archive contains raw text and retrieval context and stays local. Public tables support checking the counts and paired comparisons independently of inference. The public example exercises the actual policy.

The experiment was exploratory. The controlled set and several model outputs were inspected during development. Confidence phrases were chosen before implementation, but were visible to the authors. No independent test-set human ratings are claimed.
