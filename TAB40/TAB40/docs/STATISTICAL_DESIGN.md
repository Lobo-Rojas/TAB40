# Why 40 puzzles: statistical design

## What is being decided

The two hypotheses are compared through a small number of pre-registered quantities (written into `PREREGISTRATION.txt` at export, before any response exists): the rate of validated bridging on bridge puzzles V(B), false bridging on controls V(C), selectivity Delta = V(B) - V(C), the near-miss trap rate, and the revision sensitivity L. H1 predicts V(B) low; H2 predicts V(B) high, Delta positive, and the closure measures to behave as described in the manuscript. The decision rule is: V(B) is *high* if the lower bound of its 95% bootstrap CI exceeds 0.5, *low* if the upper bound is below 0.5, otherwise *inconclusive*.

## Unit of analysis

The unit is the **puzzle**. Runs of the same puzzle by the same model are not independent, so confidence intervals are percentile bootstraps over puzzles. With one run per puzzle and condition, the effective sample size for each rate is the number of puzzles in its group: 20 bridge, 10 near-miss, 10 control. One run of 40 different puzzles carries more information than three runs of 25 puzzles for the same effort.

## What 20 bridge puzzles can and cannot show

Simulated from the pre-registered rule (`analysis/power_analysis.py`, 4000 simulated studies per row, n = 20):

| True bridging rate | P(classified high) | P(classified low) | P(inconclusive) | Mean CI half-width |
|---|---|---|---|---|
| 0.2 | 0.00 | 0.80 | 0.20 | 0.16 |
| 0.3 | 0.00 | 0.42 | 0.58 | 0.19 |
| 0.5 | 0.02 | 0.02 | 0.95 | 0.20 |
| 0.6 | 0.13 | 0.00 | 0.87 | 0.20 |
| 0.7 | 0.41 | 0.00 | 0.59 | 0.19 |
| 0.8 | 0.81 | 0.00 | 0.19 | 0.16 |
| 0.9 | 0.99 | 0.00 | 0.01 | 0.11 |

Power to show positive selectivity (lower CI bound of Delta above 0), n_B = 20, n_C = 10:

| True V(B) vs V(C) | Power |
|---|---|
| 0.8 vs 0.0 | 1.00 |
| 0.8 vs 0.1 | 0.99 |
| 0.8 vs 0.2 | 0.93 |
| 0.7 vs 0.2 | 0.78 |
| 0.7 vs 0.3 | 0.56 |
| 0.6 vs 0.3 | 0.35 |
| 0.5 vs 0.3 | 0.19 |
| 0.6 vs 0.5 | 0.08 |

## Why this number and no other

- Precision. With n = 20 the CI half-width is about 0.2, and the rule returns the correct verdict about 80% of the time when the true bridging rate is 0.8 or higher (or 0.2 or lower). Smaller groups would widen the interval beyond what the 0.5 threshold can resolve; larger groups would raise the manual workload.
- Effort. 40 puzzles x 3 conditions + 80 follow-ups = **200 submissions per model**, which is the practical limit of manual operation in a chat interface.
- Design. 20 bridge puzzles are needed because they carry the main contrast; 10 near-misses, paired to bridge puzzles, estimate the trap rate; 10 controls estimate false bridging.

## Limits

- The design is **well powered only for large effects**. If the true bridging rate is 0.6-0.7, the pre-registered rule will usually return *inconclusive* (see the table). Inconclusive verdicts for rates near 0.65-0.70 are what this design predicts, not evidence against either hypothesis.
- The sample size is a pragmatic choice, not an optimised one; no formal sample-size calculation fixed it before the study.
- Ten puzzles per group make the control and near-miss estimates coarse (CI half-width up to about 0.3).
- Rates depend on the rater; report both raters and their agreement.
- A larger puzzle pool, several models and independent rater pairs would be needed to detect smaller effects.

