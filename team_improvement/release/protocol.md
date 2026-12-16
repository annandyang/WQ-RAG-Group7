# V2.2 evaluation plan

Baseline 6fe2ae5. Reuse the previously inspected Llama drafts for the 144 windows. Run the existing prompt on the sealed 32 controlled inputs with Llama and Mistral, plus 21 representatives with Mistral. Compare policies on identical raw drafts within each model. Keep all refusals and failures. These are engineering regressions on known examples.

- Count accepted narratives and independently audited fact fields separately. Record full-group coverage only when all member windows were evaluated.
- On each A/B pair check the measurement and signed z change, closed endpoint transition, unit equivalence or invalid-unit handling, or loss of a comparison on evidence removal. Record both relation success and success with two released narratives. Use the original V1 repair outputs where available.
- Run the confidence fixtures twice per sentence on a fixed development case with an abstaining cause. Vary only uncertain versus insufficient. Score matched decisions, safe statements accepted under both modes, and risky statements withheld under both. Exclude dev rows. These author-designed probes are visible during development and are not blind data.
- Test action selection on isolated channel changes, sign reversal, ties, invalid units and missing deviations. Measure the distribution of selected targets on real reports. Diversity cannot measure clinical or operational value.
- Preserve V2.1. If the new policy trades coverage for stricter rejection, report both results. No optimization of thresholds against the reported counts.
