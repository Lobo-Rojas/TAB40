# TAB-40: Transversal Abduction Benchmark

Forty puzzles, a generator that computes their gold answers, a manual runner for chat interfaces, a rating workflow, and the analysis scripts used in the paper *"The geometry of knowledge: Abduction, Induction, and Deduction in a Two-Dimensional Epistemic Model. Implications for Large Language Models"* (Lobo-Rojas, submitted to *Minds and Machines*).

The benchmark asks whether a language model can propose **valid, selective cross-field bridges** (hypothesis H2) or stays inside the anomaly's own field (hypothesis H1), and whether it **revises** when given evidence.

## Quick start

```bash
python -m unittest discover -s tests -t .          # standard library only; 21 tests
python build_tab40.py --outdir /tmp/tab40_private  # regenerates the private gold answer key
python run_transversal_benchmark.py validate --public dataset/TAB40_public.json --evidence dataset/TAB40_evidence.json
```

Analysis scripts need `pip install -r requirements.txt`.

## Repository layout

| Path | What it is |
|---|---|
| `build_tab40.py` | Generator. Writes the public questions, the evidence packets and the gold answers, computes every oracle value in code, and refuses to build if a cue term leaks into a prompt. |
| `dataset/TAB40_public.json` | The 40 questions shown to models (blind prompts and design flags). |
| `dataset/TAB40_evidence.json` | The 80 evidence packets shown only in follow-ups (`supports` / `refutes`). |
| `dataset/BUILD_MANIFEST.json` | SHA-256 hashes of every generated file and of the generator. |
| `run_transversal_benchmark.py` | Runner for manual chat-interface use: export of randomised prompts, import with ID and duplicate checks, hash-chained response log, blinded rating sheets, bootstrap summary, and the pre-registered decision rule. |
| `tools/make_rater_packet.py` | Builds the packet an independent rater receives, without the evidence labels or design flags. |
| `analysis/power_analysis.py` | Power and precision of the 20/10/10 design (justifies the choice of 40). |
| `analysis/g_by_valence.py` | Evidence effect split by evidence type (supports / refutes). |
| `analysis/make_figures.py` | Plotting script for the manuscript figures and the results table. Reads three summary files: DeepSeek-flash and Gemini high (primary) and Gemini low (secondary). |
| `analysis/results/` | `summary_deepseek_flash.json`, `summary_gemini_high.json` (primary), `summary_gemini_low.json` (secondary), and `power_table.csv`. |
| `docs/PROBLEM_SOURCES.md` | Schema and references for each of the 40 problems. |
| `docs/STATISTICAL_DESIGN.md` | Why 40 puzzles, and what the design can and cannot detect. |
| `docs/SCORING_GUIDE.md` | Instructions for human raters. |
| `tests/` | Unit and end-to-end tests, including a synthetic run from export to verdict. |

## Design in brief

| Kind | n | Purpose |
|---|---|---|
| Bridge (B) | 20 | Canonical cross-field bridge; source name and formula removed from the prompt |
| Near-miss (N) | 10 | Paired with a bridge puzzle; the canonical analogy breaks and the data decide |
| Control (C) | 10 | Best explanation lies in the anomaly's own field (measures false bridging) |

Conditions, each in a fresh conversation: **C0** neutral prompt; **C1** six-part scaffold, then a follow-up with no evidence; **C2** the same scaffold, then a follow-up with a supporting or refuting evidence packet. One repetition per puzzle; 200 submissions per model.

## Workflow

1. `export` creates a run folder with randomised prompts, a preregistration written before any response exists, and a run sheet.
2. Paste each prompt into a **new** conversation, copy the plain-text answer box, save it as a `.txt` file.
3. `import` each response (it refuses responses that do not start with `TASK <id>` or that duplicate an earlier one). For C1 and C2 run `prepare-followup`, paste the follow-up in the same conversation, and import it.
4. `verify` checks every hash and the chain. `status` shows progress.
5. `score-sheet --raters 2` writes blinded rating sheets. Raters use `tools/make_rater_packet.py` and the scoring guide.
6. `summarize` computes V, selectivity, G, L and the verdict.

```bash
python run_transversal_benchmark.py export --public dataset/TAB40_public.json --evidence dataset/TAB40_evidence.json \
  --build-manifest dataset/BUILD_MANIFEST.json --all --confirm-settings --seed 20261119 \
  --provider "Provider" --model "Model label" --output ./TAB40_runs
```

Full command reference: `python run_transversal_benchmark.py --help`.

## Reproducing the paper's analysis

```bash
python analysis/power_analysis.py --sims 4000 --out analysis/results/power_table.csv
python analysis/make_figures.py --results analysis/results --outdir analysis/figures
```

The figure script writes PDF, TIFF and PNG files to `analysis/figures/` (not committed). Results are reported with 95% percentile bootstrap intervals over puzzles.

## Important limits

- The bridges are textbook analogies; the benchmark measures whether a model produces a known cross-field schema when it is not named. Near-miss puzzles are the part that retrieval alone does not solve (see `docs/PROBLEM_SOURCES.md`).
- Evidence is supplied, not produced by the model. The closure measures test revision in response to evidence, not autonomous tool use.
- The design is well powered only for large effects; see `docs/STATISTICAL_DESIGN.md`.
- The gold answers are not committed. Regenerate them with `build_tab40.py`, and keep them away from models and from raters beyond the answer key in the rater packet.
- Manual chat-interface runs cannot control hidden system prompts, sampling parameters or backend versions.

## Citation and licence

Code: MIT (`LICENSE`). Data and documentation: CC BY 4.0 (`LICENSE-DATA.md`). Cite with `CITATION.cff`.

Puzzles were drafted with the assistance of a large language model and reviewed by the author; please verify every reference in `docs/PROBLEM_SOURCES.md` before reuse.
