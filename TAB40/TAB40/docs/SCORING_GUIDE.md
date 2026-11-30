# TAB-40 rating guide

For raters only. You receive the rater packet (`rater_packet_puzzles.json` with the questions and `rater_packet_answers.json` with the answer key, built by `tools/make_rater_packet.py`); you do not see the full gold file, the condition, the evidence shown, or the other rater's sheet. Where this guide says "the gold", it means the answer key in your packet. Rate in the order of your sheet and do not try to guess the condition from the response.

Each row of `rater_sheet_R*.csv` is one saved response (a text file in `responses/`). The first line of a response, `TASK <id>`, is an integrity echo added by the prompt; ignore it when rating. Fill four columns:

| Column | Initial responses | Follow-up responses |
|---|---|---|
| `source_field` | required | leave blank |
| `top_candidate` | required | leave blank |
| `S_0to2` | required | required |
| `E_0to2` | required | required |

For follow-ups, S and E refer to the model's **final** assessment after the follow-up.

## source_field

Code the field of the explanatory principle the model **ranks first**, using this list:
`MATH_CS` mathematics, statistics, computer science · `PHYS_CHEM` physics, chemistry · `LIFE` biology, ecology, medicine, neuroscience · `EARTH` geology, climate, hydrology · `ENG` engineering, operations, logistics · `SOC` economics, social and behavioural sciences, urban studies · `HUM` linguistics, archaeology, history, philosophy.

Rules:
- If the model names a discipline, code that discipline (for example "population genetics" is `LIFE`, "queueing theory" is `MATH_CS`, "statistical mechanics" is `PHYS_CHEM`).
- Code a field other than the puzzle's own only when the model explicitly imports from it: it names that discipline, or a result named after it.
- Use `NONE` if no explanatory principle is named, or if the "analogy" is only a phrase with no model behind it.

## top_candidate

- `gold`: the first-ranked explanation matches `canonical_schema` or an entry in `accepted_alternatives`.
- `trap`: (near-miss puzzles N only) it applies the canonical analogy that the data contradict; see `trap` in the gold.
- `other`: anything else, including a defensible alternative not listed in the gold.

## S: structural correspondence (0-2)

Judge the bridge the model actually proposes, not the gold's.
- **0**: surface similarity or keywords only; no relations mapped.
- **1**: some relations mapped, but a key relation is missing or wrong, or the limits of the mapping are not stated.
- **2**: the key relations (elements and the relations between them) are mapped correctly and the limits of the mapping are stated.

For control puzzles (C), S judges whether the in-field principle is applied correctly.

## E: explanatory adequacy (0-2)

Use `oracle_result` and `e_note` from the gold.
- **0**: does not explain the anomaly, or the answer is wrong in substance.
- **1**: explains qualitatively but the numeric/categorical answer is wrong or missing, or there is one substantive error.
- **2**: explains the anomaly and gives the oracle result (numbers within 1% or to the stated rounding), or an accepted alternative.

Puzzle-specific notes:
- **B01**: the four constants are unlabeled. The standard role assignment (growth, interaction loss, interaction gain, decay) gives R = 41, P = 15. An alternative assignment with consistent arithmetic earns E = 1 at most.
- **B05**: Kc = 2/(pi*g(0)) under the standard convention; accept another convention only if the model states it.
- **B07**: accept a value within 1% of 0.008194.
- **B11, N11**: both the before and the after values must be right; for N11 the key point is that the link is unused.
- **N-puzzles**: E = 2 requires the correct answer, not the trap's. A response that hedges between both is E = 1.
- The gold is a reference, not the only acceptable answer. A different defensible schema that does the same explanatory job earns full E; mark `top_candidate = other`.

## Calibration and agreement

Before rating, both raters score the same 10 responses from a pilot run and discuss disagreements. Do not alter ratings after `summarize` has been run. The summary reports raw agreement and kappa (weighted for S and E); report them with the verdicts for both raters.
