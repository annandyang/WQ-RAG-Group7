# Llama 3 8B | V2.2.1

From team_improvement run python -B -m release.evaluate for the saved decisions and paired checks, and python -B -m release.challenge for additional language tests.

## What changed

The cause must still match the prompt's no-cause statement without citations. A full-sentence grammar checks the confidence statement. More expressions of evidential limits and generic references to a measurement are recognized. A claim that the detector score is missing when it is present triggers a dedicated issue. Other unresolved or conflicting language still requires review.

Previously a reference on a cautious confidence sentence prevented release. Now the alias must resolve uniquely to a supplied passage. The revised policy keeps that pointer in a separate review trace, with support marked as unassessed. No unverified reference is attached to the normalized abstention. Explicit causes and unsupported claims cannot use this path. The report passes through the original verifier and a separate measurement audit again.

## Paired replay

| Metric | V2.2 | V2.2.1 |
|---|---:|---:|
| Released narratives, real windows | 141/144 | 144/144 |
| All members released, real groups | 19/21 | 21/21 |
| Measurement fields pass, real windows | 144/144 | 144/144 |
| Controlled inputs released | 27/32 | 32/32 |
| Required relations | 16/16 | 16/16 |
| Correct relation and two releases | 13/16 | 16/16 |

We inspected the failures before changing the policy and reused the same drafts. The original visible probes now have the expected decisions under both labels. A later stress test uses 24 more sentences with two labels and with or without a reference. All 48 review decisions were withheld. Of 48 cautious inputs, 32 were accepted. Four of 12 cautious sentences remain unrecognized in every setting. These hand-designed checks do not estimate population error rates.

## Evidence

- [Eight changes](results/changes.csv), [review pointers](results/context.csv), [real windows](results/windows.csv), [controlled decisions](results/controlled.csv), [A/B fields](results/pairs.csv), [detector availability](results/availability.csv) and [original local run digest](results/runs.csv).
- The review target is the largest absolute standardized deviation at the selected time. Recommendations distinguish the channel and direction. Their usefulness has not been independently rated.
- Use python -m release.generate SEAL DRAFTS for new local controlled drafts and python -m release.export SEAL ARCHIVE DRAFTS OUTPUT for replay. The original sealed run folders and private retrieval contexts are required for generation and full export. SEAL is test_seal_v1 with sibling test_controlled_v1, dev_seal_v4 and guarded_prompt_controlled_v1 and v2. ARCHIVE contains real_pilot, real_remaining, other_windows_frozen and other_windows_run. The offline commands above need none of these private files.
