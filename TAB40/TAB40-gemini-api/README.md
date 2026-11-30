# TAB-40 with the Gemini Developer API

Automated runner that sends the TAB-40 benchmark (see the companion repository `TAB40`) to the Gemini Developer API, using the model `gemini-3.5-flash-lite` with thinking level `high` and up to 65,536 output tokens. Standard library only (Python 3.10+).

The repository contains the public inputs only: the 40 questions, the evidence packets and the build manifest. The private gold answer key is **not** included and is never opened by this runner.

## Files

| Path | Purpose |
|---|---|
| `run_gemini_api.py` | Calls the Gemini API for each unit, saves responses as text files, and writes an audit log. |
| `run_transversal_benchmark.py` | The shared TAB-40 runner (export, import, follow-up preparation, verify, summarise). |
| `dataset/` | `TAB40_public.json`, `TAB40_evidence.json`, `BUILD_MANIFEST.json`. |
| `tests/test_gemini_api_offline.py` | Offline integration test; needs no key and no network. |
| `docs/SCORING_GUIDE.md` | Instructions for human raters. |

## Requirements

- Python 3.10+.
- A Gemini Developer API key from Google AI Studio.
- Network access to `generativelanguage.googleapis.com`.

## 1. Check the installation (no key, no network)

```bash
python3 tests/test_gemini_api_offline.py
```

It should end with `TAB-40 Gemini API OFFLINE INTEGRATION TEST: PASS`.

## 2. Validate the inputs

```bash
python3 run_transversal_benchmark.py validate \
  --public dataset/TAB40_public.json \
  --evidence dataset/TAB40_evidence.json \
  --build-manifest dataset/BUILD_MANIFEST.json
```

## 3. Create a run

Use a new run for every experiment; do not mix API responses into a manual-UI run.

```bash
python3 run_transversal_benchmark.py export \
  --public dataset/TAB40_public.json \
  --evidence dataset/TAB40_evidence.json \
  --build-manifest dataset/BUILD_MANIFEST.json \
  --all --condition all --runs 1 --seed 20261125 \
  --provider "Google AI Studio / Gemini Developer API" \
  --model "gemini-3.5-flash-lite" --model-version "gemini-3.5-flash-lite" \
  --mode gemini_api --thinking-level high --max-output-tokens 65536 \
  --confirm-api-isolation \
  --output ./TAB40_runs
```

The export reports 120 initial units, 80 follow-ups and 200 submissions in total.

## 4. Run the API calls

Set the key in the environment, or enter it at the hidden prompt. Do not write it into a file or a command line.

```bash
export GEMINI_API_KEY="..."        # or omit and type it when prompted
python3 run_gemini_api.py --output ./TAB40_runs --run-id RUN_ID --limit-api-calls 20
```

Re-run the same command to resume. The runner stops at the limit, so you can check the first responses before spending the rest of the budget.

## 5. Verify and summarise

```bash
python3 run_transversal_benchmark.py verify --output ./TAB40_runs --run-id RUN_ID
python3 run_transversal_benchmark.py status --output ./TAB40_runs --run-id RUN_ID
```

Ratings are done by human raters, blinded, as described in `docs/SCORING_GUIDE.md`. Then run `summarize` on the rated sheets.

## Configurations used in the paper

- **Primary:** `--thinking-level high` (results in `summary_gemini_high.json`).
- **Secondary:** `--thinking-level low` (results in `summary_gemini_low.json`), reported as a comparison only.

Run each configuration as its own export, with its own run ID and manifest.

## Notes

- Each unit is a single API request. The runner keeps the initial and follow-up responses separate, as in the manual protocol.
- Each saved record stores the prompt and response SHA-256 hashes, the timestamp, the Gemini response ID, the model version reported by the API, the finish reason and the token usage. The run manifest records the runner hash, and the export command records the thinking level and output-token limit.
- Pricing and quotas are set by Google and change over time; check your AI Studio account before a full run.
- The model version is taken from the API response, so compare it with the model ID you requested.

## Limits

These are the same as for the manual protocol: textbook analogies, supplied rather than produced evidence, and a design that is well powered only for large effects. See the companion repository's README for details.

## Licence

Code: MIT (`LICENSE`). Data and documentation: CC BY 4.0 (`LICENSE-DATA.md`).
